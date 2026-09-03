#!/usr/bin/env python3
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F


RESEARCH_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[4]
CONFIG_PATH = Path(__file__).resolve().parent / "training_config.json"
FACTOR_PY = Path(__file__).resolve().parent / "factor_r3.py"
SPEC_MD = RESEARCH_DIR / "SPEC.md"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quant_core.data.adapter import MatrixAdapter  # noqa: E402


def _load_factor_module():
    spec = importlib.util.spec_from_file_location("xlstm_factorvae_factor", FACTOR_PY)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载 factor_r3.py: {FACTOR_PY}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FM = _load_factor_module()
Stage1Model = FM.Stage1Model
FactorVAEAggregator = FM.FactorVAEAggregator


@dataclass
class FeaturePack:
    dataset: str
    dates: pd.DatetimeIndex
    symbols: list[str]
    values: np.ndarray
    labels: np.ndarray
    forward_returns: np.ndarray
    tradeable: np.ndarray
    scaler: dict[str, list[float]]


@dataclass
class LabelPack:
    dates: pd.DatetimeIndex
    symbols: list[str]
    labels: np.ndarray
    forward_returns: np.ndarray
    tradeable: np.ndarray


def _deep_update(base: dict, override: dict) -> dict:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_update(base[key], value)
        else:
            base[key] = value
    return base


def _load_config() -> dict:
    with CONFIG_PATH.open(encoding="utf-8") as f:
        cfg = json.load(f)
    override = os.environ.get("AQH_XLSTM_CONFIG_OVERRIDE")
    if override:
        override_path = Path(override)
        if not override_path.is_absolute():
            override_path = ROOT / override_path
        with override_path.open(encoding="utf-8") as f:
            _deep_update(cfg, json.load(f))
        cfg["_config_override"] = str(override_path)
        try:
            cfg["_config_override_for_command"] = str(override_path.relative_to(ROOT))
        except ValueError:
            cfg["_config_override_for_command"] = str(override_path)
    return cfg


def _round_dir(round_name: str) -> Path:
    return RESEARCH_DIR / "rounds" / round_name


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _append_jsonl(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _log(round_name: str, message: str, *, log_file: Path | None = None) -> None:
    line = f"[XLSTM-FVAE] {time.strftime('%Y-%m-%d %H:%M:%S')} {message}"
    print(line, flush=True)
    target = log_file or (_round_dir(round_name) / "logs" / "train_full.log")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _guard_training_allowed() -> None:
    if not os.environ.get("AQH_XLSTM_ALLOW_TRAINING"):
        raise SystemExit(
            "正式训练只能在 Featurize 显式任务中运行。"
            "如已在云端确认执行, 设置 AQH_XLSTM_ALLOW_TRAINING=1。"
        )


def _years_from_args(args: argparse.Namespace) -> list[int]:
    if getattr(args, "years", ""):
        years: list[int] = []
        for part in str(args.years).split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                start, end = [int(x) for x in part.split("-", 1)]
                years.extend(range(start, end + 1))
            else:
                years.append(int(part))
        return sorted(dict.fromkeys(years))
    return list(range(2018, 2027))


def _torch_device() -> torch.device:
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def _device_from_arg(value: str) -> torch.device:
    raw = str(value or "auto").strip().lower()
    if raw == "auto":
        return _torch_device()
    if raw == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("请求 cuda 设备但 torch.cuda.is_available() 为 False")
    return torch.device(raw)


def _datasets_from_arg(value: str) -> list[str]:
    if not str(value or "").strip():
        return list(FM.DATASETS)
    datasets: list[str] = []
    for part in str(value).split(","):
        dataset = part.strip()
        if not dataset:
            continue
        if dataset not in FM.DATASETS:
            raise ValueError(f"未知 dataset={dataset}; allowed={list(FM.DATASETS)}")
        datasets.append(dataset)
    return sorted(dict.fromkeys(datasets), key=list(FM.DATASETS).index)


def _seeds_from_arg(value: str, cfg: dict) -> list[int]:
    if not str(value or "").strip():
        return [int(seed) for seed in cfg["common_hyperparams"]["seeds"]]
    seeds: list[int] = []
    for part in str(value).split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, end = [int(x) for x in part.split("-", 1)]
            seeds.extend(range(start, end + 1))
        else:
            seeds.append(int(part))
    return sorted(dict.fromkeys(seeds))


def _batch_size_dates(cfg: dict) -> int:
    return max(1, int(cfg["common_hyperparams"].get("batch_size_dates", 1)))


def _make_grad_scaler(enabled: bool):
    if not enabled:
        try:
            return torch.amp.GradScaler("cuda", enabled=False)
        except (AttributeError, TypeError):
            return torch.cuda.amp.GradScaler(enabled=False)
    try:
        return torch.amp.GradScaler("cuda", enabled=True)
    except (AttributeError, TypeError):
        return torch.cuda.amp.GradScaler(enabled=True)


def _autocast_context(enabled: bool):
    if not enabled:
        return nullcontext()
    try:
        return torch.amp.autocast("cuda", enabled=True)
    except (AttributeError, TypeError):
        return torch.cuda.amp.autocast(enabled=True)


def _set_runtime_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _xlstm_block_pattern(cfg: dict) -> tuple[str, ...]:
    raw = cfg["xlstm_hyperparams"].get("block_pattern", ["m", "m", "m", "s"])
    return tuple(str(x) for x in raw)


def _gpu_util_sample() -> str:
    if not shutil.which("nvidia-smi"):
        return ""
    cmd = [
        "nvidia-smi",
        "--query-gpu=memory.used,utilization.gpu",
        "--format=csv,noheader,nounits",
    ]
    try:
        return subprocess.check_output(cmd, text=True, timeout=3).strip()
    except Exception:
        return ""


def _configure_torch_runtime(cfg: dict) -> None:
    torch.set_num_threads(int(os.environ.get("AQH_XLSTM_TORCH_THREADS", "4")))
    if not torch.cuda.is_available():
        return
    torch.set_float32_matmul_precision(cfg["xlstm_hyperparams"].get("matmul_precision", "high"))
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True
    torch.backends.cudnn.benchmark = True


def _choose_concurrency(cfg: dict) -> tuple[int, str]:
    fea = cfg["featurize"]
    default = int(fea.get("default_concurrency", 2))
    max_idle = int(fea.get("max_concurrency_if_gpu_idle", default))
    policy = fea.get("gpu_idle_policy", {})
    sample = _gpu_util_sample()
    if not sample:
        return default, "nvidia-smi unavailable"
    first = sample.splitlines()[0].split(",")
    try:
        mem_used = int(float(first[0].strip()))
        util = int(float(first[1].strip()))
    except Exception:
        return default, f"unparsed nvidia-smi sample: {sample}"
    mem_ok = mem_used <= int(policy.get("idle_memory_used_mb_lte", 1024))
    util_ok = util <= int(policy.get("idle_utilization_pct_lte", 10))
    if mem_ok and util_ok:
        return max(default, max_idle), f"gpu idle: memory_used={mem_used}MiB util={util}%"
    return default, f"gpu busy: memory_used={mem_used}MiB util={util}%"


def build_task_plan(round_name: str) -> dict:
    cfg = _load_config()
    config_override = cfg.get("_config_override", "")
    command_override = cfg.get("_config_override_for_command", config_override)
    override_prefix = f"AQH_XLSTM_CONFIG_OVERRIDE={config_override} " if config_override else ""
    command_override_prefix = f"AQH_XLSTM_CONFIG_OVERRIDE={command_override} " if command_override else ""
    seeds = cfg["common_hyperparams"]["seeds"]
    datasets = cfg["featurize"]["datasets"]
    tasks = []
    for seed in seeds:
        for dataset in datasets:
            tasks.append({
                "task_id": f"{dataset}_seed{seed}",
                "dataset": dataset,
                "seed": seed,
                "phase": "stage1",
                "command": (
                    command_override_prefix +
                    "AQH_XLSTM_ALLOW_TRAINING=1 "
                    f"AQH_XLSTM_DATASET={dataset} "
                    f"AQH_XLSTM_SEED={seed} "
                    f"python factor/panyue/xlstm_factorvae_multifreq/exploration/train_xlstm_factorvae.py "
                    f"train-stage1 --round {round_name} --dataset {dataset} --seed {seed}"
                ),
                "checkpoint_subdir": f"checkpoints/stage1/{dataset}",
                "log_file": f"logs/train_{dataset}_seed{seed}.log",
            })
    return {
        "schema_version": "xlstm_featurize_task_plan.v2",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "factor_name": "xlstm_factorvae_multifreq",
        "factor_code": cfg["factor_code"],
        "round": round_name,
        "config_override": command_override,
        "config_override_resolved": config_override,
        "target": cfg["target"],
        "cloud_root_layout": cfg["featurize"]["cloud_root_layout"],
        "selected_remote": cfg["featurize"].get("selected_remote"),
        "default_concurrency": cfg["featurize"]["default_concurrency"],
        "max_concurrency_if_gpu_idle": cfg["featurize"].get(
            "max_concurrency_if_gpu_idle",
            cfg["featurize"]["default_concurrency"],
        ),
        "gpu_idle_policy": cfg["featurize"].get("gpu_idle_policy", {}),
        "total_tasks": len(tasks),
        "tasks": tasks,
        "sample_in_quick_gate": cfg["featurize"].get("sample_in_quick_gate", {}),
        "stage2_command": (
            command_override_prefix +
            "AQH_XLSTM_ALLOW_TRAINING=1 "
            "python factor/panyue/xlstm_factorvae_multifreq/exploration/train_xlstm_factorvae.py "
            f"train-stage2 --round {round_name}"
        ),
        "loss_logging": cfg["loss_logging"],
        "gpu_io_policy": {
            **cfg.get("gpu_io_policy", {
            "load_matrix_once_per_task": True,
            "no_parquet_read_inside_epoch": True,
            "non_blocking_transfer": True,
            "amp": cfg["xlstm_hyperparams"]["amp"],
            }),
            "batch_size_dates": cfg["common_hyperparams"]["batch_size_dates"],
            "batch_size_dates_mode": cfg["common_hyperparams"].get("batch_size_dates_mode", "date_gradient_accumulation"),
        },
    }


def cmd_plan(args: argparse.Namespace) -> int:
    plan = build_task_plan(args.round)
    out = _round_dir(args.round) / "logs" / "featurize_task_plan.json"
    _write_json(out, plan)
    print(json.dumps({
        "status": "planned",
        "path": str(out),
        "total_tasks": plan["total_tasks"],
        "default_concurrency": plan["default_concurrency"],
        "max_concurrency_if_gpu_idle": plan["max_concurrency_if_gpu_idle"],
        "selected_remote": plan["selected_remote"],
        "target": plan["target"],
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_prepare_cache(args: argparse.Namespace) -> int:
    datasets = [part.strip() for part in str(args.datasets).split(",") if part.strip()]
    if not datasets:
        datasets = list(FM.DATASETS)
    rows = []
    for dataset in datasets:
        if dataset not in FM.DATASETS:
            raise ValueError(f"未知 dataset: {dataset}")
        cache_dir = _round_dir(args.round) / "cache" / "feature_pack" / dataset
        start = time.time()
        pack = build_feature_pack(dataset, cache_dir=cache_dir)
        rows.append({
            "dataset": dataset,
            "cache_dir": str(cache_dir),
            "dates": int(len(pack.dates)),
            "symbols": int(len(pack.symbols)),
            "values_shape": list(pack.values.shape),
            "seconds": round(time.time() - start, 3),
        })
        _log(args.round, f"prepared feature cache dataset={dataset} shape={pack.values.shape} cache_dir={cache_dir}")
    status = {
        "status": "done",
        "phase": "prepare-cache",
        "round": args.round,
        "rows": rows,
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }
    out = _round_dir(args.round) / "logs" / "prepare_cache_status.json"
    _write_json(out, status)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def _dataset_fields(dataset: str) -> list[str]:
    base = [FM.CLOSE, FM.ADJ, FM.UNIVERSE, FM.ST_FLAG, FM.SUSPENDED, FM.LISTED_DATE]
    daily = [FM.OPEN, FM.HIGH, FM.LOW, FM.VOLUME, FM.VWAP, FM.TURNOVER, FM.AMOUNT, FM.MARKET_CAP]
    if dataset == "intraday":
        return sorted(set(base + list(FM.INTRADAY_FIELDS)))
    if dataset in {"daily", "weekly"}:
        return sorted(set(base + daily))
    raise ValueError(f"未知 dataset: {dataset}")


def _load_matrices(fields: Iterable[str], *, start: str = "2005-01-01", end: str | None = None) -> dict[str, pd.DataFrame]:
    adapter = MatrixAdapter(matrix_root=ROOT / ".data" / "matrix")
    out: dict[str, pd.DataFrame] = {}
    for field in fields:
        df = adapter.get_matrix(field, start=start, end=end, warn_stale=False)
        if not isinstance(df.index, pd.DatetimeIndex):
            df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
        out[field] = df.sort_index()
    return out


def _common_symbols(frames: Iterable[pd.DataFrame]) -> list[str]:
    symbols: set[str] | None = None
    for frame in frames:
        cols = set(str(c) for c in frame.columns)
        symbols = cols if symbols is None else symbols & cols
    return sorted(symbols or [])


def _cs_zscore_np(x: np.ndarray) -> np.ndarray:
    mean = np.nanmean(x)
    std = np.nanstd(x)
    if not np.isfinite(std) or std <= 1e-12:
        return np.full_like(x, np.nan, dtype=np.float32)
    return ((x - mean) / std).astype(np.float32)


def _stack_frames(frames: list[pd.DataFrame], calendar: pd.DatetimeIndex, symbols: list[str]) -> np.ndarray:
    arrs = []
    for frame in frames:
        arrs.append(frame.reindex(index=calendar, columns=symbols).to_numpy(dtype=np.float32))
    values = np.stack(arrs, axis=-1).astype(np.float32, copy=False)
    return values


def _weekly_feature_values(data: dict[str, pd.DataFrame], calendar: pd.DatetimeIndex, symbols: list[str]) -> np.ndarray:
    close = (data[FM.CLOSE] * data[FM.ADJ]).reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    open_ = (data[FM.OPEN] * data[FM.ADJ]).reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    high = (data[FM.HIGH] * data[FM.ADJ]).reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    low = (data[FM.LOW] * data[FM.ADJ]).reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    amount = data[FM.AMOUNT].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    volume = data[FM.VOLUME].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    turnover = data[FM.TURNOVER].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    market_cap = data[FM.MARKET_CAP].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    ret_1d = np.full_like(close, np.nan, dtype=np.float32)
    with np.errstate(divide="ignore", invalid="ignore"):
        ret_1d[1:] = np.log(close[1:] / close[:-1])
    n_dates, n_symbols = close.shape
    out = np.full((n_dates, n_symbols, 18), np.nan, dtype=np.float32)
    for end_pos in range(4, n_dates):
        s = end_pos - 4
        block_close = close[s:end_pos + 1]
        block_open = open_[s:end_pos + 1]
        block_high = high[s:end_pos + 1]
        block_low = low[s:end_pos + 1]
        block_amount = amount[s:end_pos + 1]
        block_volume = volume[s:end_pos + 1]
        block_turnover = turnover[s:end_pos + 1]
        end_close = close[end_pos]
        mv = market_cap[end_pos]
        with np.errstate(divide="ignore", invalid="ignore"):
            f0 = block_open[0] / end_close - 1.0
            f1 = np.nanmax(block_high, axis=0) / end_close - 1.0
            f2 = np.nanmin(block_low, axis=0) / end_close - 1.0
            f3 = np.log(end_close / close[end_pos - 5]) if end_pos >= 5 else np.full(n_symbols, np.nan)
            f4 = (np.nansum(block_amount, axis=0) / np.nansum(block_volume, axis=0)) / end_close - 1.0
            f5 = np.log1p(np.nansum(block_volume, axis=0))
            f6 = np.nansum(block_turnover, axis=0)
            f7 = end_close / close[end_pos - 24] - 1.0 if end_pos >= 24 else np.full(n_symbols, np.nan)
            f8 = end_close / close[end_pos - 49] - 1.0 if end_pos >= 49 else np.full(n_symbols, np.nan)
            f9 = end_close / close[end_pos - 99] - 1.0 if end_pos >= 99 else np.full(n_symbols, np.nan)
            if end_pos >= 99:
                tail = ret_1d[end_pos - 99:end_pos + 1]
                block_ret = np.nansum(tail.reshape(20, 5, n_symbols), axis=1)
                f10 = np.nanstd(block_ret, axis=0)
            else:
                f10 = np.full(n_symbols, np.nan)
            if end_pos >= 25:
                fast = np.nanmean(close[max(0, end_pos - 11):end_pos + 1], axis=0)
                slow = np.nanmean(close[max(0, end_pos - 25):end_pos + 1], axis=0)
                f11 = (fast - slow) / end_close
            else:
                f11 = np.full(n_symbols, np.nan)
            f12 = np.nansum(block_amount, axis=0) / mv
            f13 = _cs_zscore_np(np.log(np.where(mv > 0, mv, np.nan)) ** 3)
            f14 = np.nansum(np.abs(ret_1d[s:end_pos + 1]), axis=0) / np.nansum(block_amount, axis=0)
            f15 = (np.nanmax(block_high, axis=0) - np.nanmin(block_low, axis=0)) / end_close
            f16 = block_open[0] / close[end_pos - 5] - 1.0 if end_pos >= 5 else np.full(n_symbols, np.nan)
            f17 = (end_close - np.nanmin(block_low, axis=0)) / (
                np.nanmax(block_high, axis=0) - np.nanmin(block_low, axis=0)
            )
        out[end_pos] = np.stack(
            [f0, f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, f12, f13, f14, f15, f16, f17],
            axis=-1,
        ).astype(np.float32)
    return out


def _label_pack(data: dict[str, pd.DataFrame], *, symbols: list[str] | None = None) -> LabelPack:
    close = data[FM.CLOSE] * data[FM.ADJ]
    calendar = pd.DatetimeIndex(close.index)
    if symbols is None:
        symbols = _common_symbols([data[FM.CLOSE], data[FM.ADJ], data[FM.UNIVERSE]])
    close = close.reindex(index=calendar, columns=symbols)
    with np.errstate(divide="ignore", invalid="ignore"):
        forward_returns = close.shift(-21) / close.shift(-1) - 1.0
    labels = (forward_returns > 0).astype(float)
    labels = labels.where(forward_returns.notna())
    universe = data[FM.UNIVERSE].reindex(index=calendar, columns=symbols).fillna(0).to_numpy() > 0.5
    st = data[FM.ST_FLAG].reindex(index=calendar, columns=symbols).fillna(0).to_numpy() > 0.5
    suspended = data[FM.SUSPENDED].reindex(index=calendar, columns=symbols).fillna(0).to_numpy() > 0.5
    listed_frame = data[FM.LISTED_DATE].reindex(columns=symbols)
    listed = pd.to_datetime(listed_frame.ffill().bfill().iloc[-1], errors="coerce")
    listed_valid = listed.notna().to_numpy()
    listed_ord = listed.to_numpy(dtype="datetime64[D]").astype("int64")
    date_ord = calendar.to_numpy(dtype="datetime64[D]").astype("int64")
    listed_ok = ((date_ord[:, None] - listed_ord[None, :]) >= 60) & listed_valid[None, :]
    close_ok = close.notna().to_numpy()
    tradeable = universe & (~st) & (~suspended) & listed_ok & close_ok
    return LabelPack(
        dates=calendar,
        symbols=symbols,
        labels=labels.to_numpy(dtype=np.float32),
        forward_returns=forward_returns.to_numpy(dtype=np.float32),
        tradeable=tradeable,
    )


def _fit_scaler(values: np.ndarray, dates: pd.DatetimeIndex) -> dict[str, list[float]]:
    anchor = np.asarray(dates <= pd.Timestamp("2016-12-31"))
    if not anchor.any():
        anchor = np.ones(len(dates), dtype=bool)
    n_feat = values.shape[-1]
    median = np.zeros(n_feat, dtype=np.float32)
    scale = np.ones(n_feat, dtype=np.float32)
    lower = np.zeros(n_feat, dtype=np.float32)
    upper = np.zeros(n_feat, dtype=np.float32)
    for j in range(n_feat):
        x = values[anchor, :, j].reshape(-1)
        x = x[np.isfinite(x)]
        if x.size == 0:
            med, mad = 0.0, 1.0
        else:
            med = float(np.median(x))
            mad = float(np.median(np.abs(x - med)))
            if not np.isfinite(mad) or mad <= 1e-8:
                std = float(np.std(x))
                mad = std / 1.4826 if np.isfinite(std) and std > 1e-8 else 1.0
        median[j] = med
        scale[j] = max(1.4826 * mad, 1e-6)
        lower[j] = med - 7.0 * mad
        upper[j] = med + 7.0 * mad
    return {
        "median": median.tolist(),
        "scale": scale.tolist(),
        "lower": lower.tolist(),
        "upper": upper.tolist(),
    }


def _apply_scaler_np(x: np.ndarray, scaler: dict[str, list[float]]) -> np.ndarray:
    median = np.asarray(scaler["median"], dtype=np.float32).reshape(1, 1, -1)
    scale = np.asarray(scaler["scale"], dtype=np.float32).reshape(1, 1, -1)
    lower = np.asarray(scaler["lower"], dtype=np.float32).reshape(1, 1, -1)
    upper = np.asarray(scaler["upper"], dtype=np.float32).reshape(1, 1, -1)
    out = np.clip(x.astype(np.float32, copy=True), lower, upper)
    out = (out - median) / np.where(np.abs(scale) < 1e-6, 1.0, scale)
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)


def _load_feature_pack_cache(dataset: str, cache_dir: Path) -> FeaturePack | None:
    meta_path = cache_dir / "meta.json"
    required = ["values.npy", "labels.npy", "forward_returns.npy", "tradeable.npy", "meta.json"]
    if not all((cache_dir / name).exists() for name in required):
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("dataset") != dataset:
            return None
        return FeaturePack(
            dataset=dataset,
            dates=pd.DatetimeIndex(pd.to_datetime(meta["dates"])),
            symbols=[str(s) for s in meta["symbols"]],
            values=np.load(cache_dir / "values.npy", mmap_mode="r"),
            labels=np.load(cache_dir / "labels.npy", mmap_mode="r"),
            forward_returns=np.load(cache_dir / "forward_returns.npy", mmap_mode="r"),
            tradeable=np.load(cache_dir / "tradeable.npy", mmap_mode="r"),
            scaler=dict(meta["scaler"]),
        )
    except Exception:
        return None


def _write_feature_pack_cache(pack: FeaturePack, cache_dir: Path) -> None:
    if cache_dir.exists():
        required = ["values.npy", "labels.npy", "forward_returns.npy", "tradeable.npy", "meta.json"]
        if all((cache_dir / name).exists() for name in required):
            return
        shutil.rmtree(cache_dir)
    tmp_dir = cache_dir.with_name(f"{cache_dir.name}.tmp.{os.getpid()}")
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    np.save(tmp_dir / "values.npy", np.asarray(pack.values, dtype=np.float32))
    np.save(tmp_dir / "labels.npy", np.asarray(pack.labels, dtype=np.float32))
    np.save(tmp_dir / "forward_returns.npy", np.asarray(pack.forward_returns, dtype=np.float32))
    np.save(tmp_dir / "tradeable.npy", np.asarray(pack.tradeable, dtype=np.bool_))
    meta = {
        "schema_version": "xlstm_feature_pack_cache.v1",
        "dataset": pack.dataset,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "dates": [pd.Timestamp(d).strftime("%Y-%m-%d") for d in pack.dates],
        "symbols": pack.symbols,
        "scaler": pack.scaler,
        "values_shape": list(pack.values.shape),
        "labels_shape": list(pack.labels.shape),
        "pre_scaled": True,
    }
    _write_json(tmp_dir / "meta.json", meta)
    try:
        shutil.move(str(tmp_dir), str(cache_dir))
    except FileExistsError:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def build_feature_pack(dataset: str, *, end: str | None = None, cache_dir: Path | None = None) -> FeaturePack:
    if end is None and cache_dir is not None and os.environ.get("AQH_XLSTM_DISABLE_FEATURE_CACHE") != "1":
        cached = _load_feature_pack_cache(dataset, cache_dir)
        if cached is not None:
            return cached
    data = _load_matrices(_dataset_fields(dataset), end=end)
    label_symbols = _common_symbols([data[FM.CLOSE], data[FM.ADJ], data[FM.UNIVERSE]])
    label_pack = _label_pack(data, symbols=label_symbols)
    calendar = label_pack.dates
    if dataset == "daily":
        frames = FM._daily_feature_frames(data)
        symbols = _common_symbols(frames + [data[FM.CLOSE], data[FM.UNIVERSE]])
        values = _stack_frames(frames, calendar, symbols)
    elif dataset == "intraday":
        frames = [data[field] for field in FM.INTRADAY_FIELDS]
        symbols = _common_symbols(frames + [data[FM.CLOSE], data[FM.UNIVERSE]])
        values = _stack_frames(frames, calendar, symbols)
    elif dataset == "weekly":
        symbols = _common_symbols([data[FM.CLOSE], data[FM.OPEN], data[FM.HIGH], data[FM.LOW], data[FM.AMOUNT], data[FM.VOLUME]])
        values = _weekly_feature_values(data, calendar, symbols)
    else:
        raise ValueError(f"未知 dataset: {dataset}")
    label_pack = _label_pack(data, symbols=symbols)
    scaler = _fit_scaler(values, calendar)
    values = _apply_scaler_np(values, scaler)
    pack = FeaturePack(
        dataset=dataset,
        dates=calendar,
        symbols=symbols,
        values=values,
        labels=label_pack.labels,
        forward_returns=label_pack.forward_returns,
        tradeable=label_pack.tradeable,
        scaler=scaler,
    )
    if end is None and cache_dir is not None and os.environ.get("AQH_XLSTM_DISABLE_FEATURE_CACHE") != "1":
        _write_feature_pack_cache(pack, cache_dir)
    return pack


def build_label_pack() -> LabelPack:
    data = _load_matrices([FM.CLOSE, FM.ADJ, FM.UNIVERSE, FM.ST_FLAG, FM.SUSPENDED, FM.LISTED_DATE])
    return _label_pack(data)


def _seq_indices(dataset: str, idx: int) -> np.ndarray | None:
    if dataset == "weekly":
        start = idx - (FM.SEQ_LEN - 1) * FM.WEEKLY_BLOCK_DAYS
        if start < 0:
            return None
        return np.arange(start, idx + 1, FM.WEEKLY_BLOCK_DAYS)
    start = idx - FM.SEQ_LEN + 1
    if start < 0:
        return None
    return np.arange(start, idx + 1)


def _window_indices(pack: FeaturePack | LabelPack, model_year: int, *, seq_dataset: str | None = None) -> tuple[list[int], list[int]]:
    cfg = _load_config()
    train_years = int(cfg["common_hyperparams"]["train_window_years"])
    train_asof = pd.Timestamp(f"{model_year - 1}-12-31")
    years = np.asarray(pack.dates.year)
    valid: list[int] = []
    for idx, dt in enumerate(pack.dates):
        if seq_dataset and _seq_indices(seq_dataset, idx) is None:
            continue
        label_end_idx = idx + 21
        if label_end_idx >= len(pack.dates):
            continue
        if pack.dates[label_end_idx] > train_asof:
            continue
        valid.append(idx)
    train = [i for i in valid if (model_year - train_years - 1) <= years[i] <= model_year - 2]
    val = [i for i in valid if years[i] == model_year - 1]
    return train, val


def _batch_from_pack(
    pack: FeaturePack,
    idx: int,
    *,
    rng: np.random.Generator,
    max_symbols: int = 0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    seq = _seq_indices(pack.dataset, idx)
    if seq is None:
        return None
    valid = pack.tradeable[idx] & np.isfinite(pack.labels[idx]) & np.isfinite(pack.forward_returns[idx])
    if not valid.any():
        return None
    symbols_idx = np.flatnonzero(valid)
    if max_symbols and len(symbols_idx) > max_symbols:
        symbols_idx = rng.choice(symbols_idx, size=max_symbols, replace=False)
    x = pack.values[np.ix_(seq, symbols_idx, np.arange(pack.values.shape[-1]))]
    x = np.ascontiguousarray(np.transpose(x, (1, 0, 2)), dtype=np.float32)
    y = pack.labels[idx, symbols_idx].astype(np.float32)
    ret = pack.forward_returns[idx, symbols_idx].astype(np.float32)
    return x, y, ret


def _rank_corr(a: np.ndarray, b: np.ndarray) -> float:
    mask = np.isfinite(a) & np.isfinite(b)
    if mask.sum() < 20:
        return float("nan")
    ar = pd.Series(a[mask]).rank().to_numpy()
    br = pd.Series(b[mask]).rank().to_numpy()
    if np.nanstd(ar) <= 1e-12 or np.nanstd(br) <= 1e-12:
        return float("nan")
    return float(np.corrcoef(ar, br)[0, 1])


def _evaluate_stage1(model, pack: FeaturePack, idxs: list[int], device: torch.device, *, max_symbols: int = 0) -> tuple[float, float, int]:
    model.eval()
    rng = np.random.default_rng(7)
    corrs: list[float] = []
    bces: list[float] = []
    obs = 0
    with torch.no_grad():
        for idx in idxs:
            batch = _batch_from_pack(pack, idx, rng=rng, max_symbols=max_symbols)
            if batch is None:
                continue
            x_np, y_np, ret_np = batch
            x = torch.from_numpy(x_np).to(device, non_blocking=True)
            y = torch.from_numpy(y_np).to(device, non_blocking=True)
            score, _variance = model(x)
            bce = F.binary_cross_entropy_with_logits(score, y)
            pred = score.detach().cpu().numpy()
            corrs.append(_rank_corr(pred, ret_np))
            bces.append(float(bce.detach().cpu()))
            obs += int(len(y_np))
    clean = [c for c in corrs if np.isfinite(c)]
    return (float(np.mean(clean)) if clean else float("nan"), float(np.mean(bces)) if bces else float("nan"), obs)


def _weak_columns(dim: int) -> list[str]:
    return [f"weak_{i:03d}" for i in range(dim)]


def _append_weak_chunk(
    writer_state: dict,
    path: Path,
    *,
    date: pd.Timestamp,
    symbols: list[str],
    weak: np.ndarray,
    meta: dict,
) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    frame = pd.DataFrame(weak, columns=_weak_columns(int(weak.shape[1])))
    frame.insert(0, "order_book_id", symbols)
    frame.insert(0, "date", pd.Timestamp(date))
    for key, value in meta.items():
        frame[key] = value
    table = pa.Table.from_pandas(frame, preserve_index=False)
    if writer_state.get("writer") is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        writer_state["writer"] = pq.ParquetWriter(path, table.schema, compression="zstd")
    writer_state["writer"].write_table(table)


def _predict_stage1_outputs(
    model,
    pack: FeaturePack,
    idxs: list[int],
    device: torch.device,
    *,
    weak_path: Path | None = None,
    weak_meta: dict | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, dict | None]:
    model.eval()
    scores = []
    variances = []
    out_dates = []
    rng = np.random.default_rng(13)
    writer_state: dict = {"writer": None}
    if weak_path is not None and weak_path.exists():
        weak_path.unlink()
    try:
        with torch.no_grad():
            for idx in idxs:
                seq = _seq_indices(pack.dataset, idx)
                if seq is None:
                    continue
                valid = pack.tradeable[idx]
                symbols_idx = np.flatnonzero(valid)
                score_row = np.full(len(pack.symbols), np.nan, dtype=np.float32)
                var_row = np.full(len(pack.symbols), np.nan, dtype=np.float32)
                if len(symbols_idx) > 0:
                    batch_symbols = np.array_split(symbols_idx, max(1, math.ceil(len(symbols_idx) / 2048)))
                    for chunk in batch_symbols:
                        x = pack.values[np.ix_(seq, chunk, np.arange(pack.values.shape[-1]))]
                        x = np.ascontiguousarray(np.transpose(x, (1, 0, 2)), dtype=np.float32)
                        xt = torch.from_numpy(x).to(device, non_blocking=True)
                        emb = model.encoder(xt)
                        pred = model.score_head(emb).squeeze(-1)
                        var = F.softplus(model.var_head(emb).squeeze(-1)) + 1e-4
                        score_row[chunk] = pred.detach().cpu().numpy()
                        var_row[chunk] = var.detach().cpu().numpy()
                        if weak_path is not None:
                            _append_weak_chunk(
                                writer_state,
                                weak_path,
                                date=pd.Timestamp(pack.dates[idx]),
                                symbols=[pack.symbols[int(i)] for i in chunk],
                                weak=emb.detach().cpu().numpy().astype(np.float32, copy=False),
                                meta=weak_meta or {},
                            )
                scores.append(score_row)
                variances.append(var_row)
                out_dates.append(pack.dates[idx])
                if len(out_dates) % 50 == 0:
                    _ = rng.integers(0, 10)
    finally:
        writer = writer_state.get("writer")
        if writer is not None:
            writer.close()
    weak_payload = None
    if weak_path is not None:
        weak_payload = {
            "weak_path": str(weak_path),
            "weak_rows_written": int(sum(np.asarray(pack.tradeable[idx]).sum() for idx in idxs if _seq_indices(pack.dataset, idx) is not None)),
        }
    return (
        pd.DataFrame(scores, index=pd.DatetimeIndex(out_dates), columns=pack.symbols),
        pd.DataFrame(variances, index=pd.DatetimeIndex(out_dates), columns=pack.symbols),
        weak_payload,
    )


def _predict_stage1(model, pack: FeaturePack, idxs: list[int], device: torch.device) -> tuple[pd.DataFrame, pd.DataFrame]:
    scores, variances, _weak = _predict_stage1_outputs(model, pack, idxs, device)
    return scores, variances


def _stage1_checkpoint_path(round_name: str, dataset: str, model_year: int, seed: int) -> Path:
    return _round_dir(round_name) / "checkpoints" / "stage1" / dataset / str(model_year) / f"seed_{seed}.pt"


def _load_stage1_model_for_inference(
    round_name: str,
    dataset: str,
    model_year: int,
    seed: int,
    device: torch.device,
) -> tuple[torch.nn.Module, dict, Path]:
    path = _stage1_checkpoint_path(round_name, dataset, model_year, seed)
    if not path.exists():
        raise FileNotFoundError(f"缺少 Stage-1 checkpoint: {path}")
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload.get("config", {})
    state_dict = payload["state_dict"]
    d_in = int(config.get("d_in") or state_dict["encoder.input_proj.weight"].shape[1])
    model = Stage1Model(
        d_in=d_in,
        d_model=int(config.get("d_model", 64)),
        n_heads=int(config.get("n_heads", 4)),
        dropout=float(config.get("dropout", 0.1)),
        block_pattern=tuple(config.get("block_pattern", ("m", "m", "m", "s"))),
    ).to(device)
    model.load_state_dict(state_dict, strict=True)
    model.eval()
    return model, payload, path


def _serving_indices_for_year(pack: FeaturePack, model_year: int) -> list[int]:
    idxs: list[int] = []
    for idx, dt in enumerate(pack.dates):
        if int(pd.Timestamp(dt).year) != int(model_year):
            continue
        if _seq_indices(pack.dataset, idx) is None:
            continue
        if not bool(np.asarray(pack.tradeable[idx]).any()):
            continue
        idxs.append(idx)
    return idxs


def _stage1_serving_base(round_name: str, dataset: str, model_year: int) -> Path:
    return _round_dir(round_name) / "results" / "stage1_serving" / dataset / str(model_year)


def _save_stage1_checkpoint(model, pack: FeaturePack, model_year: int, seed: int, round_name: str, metrics: dict) -> Path:
    cfg = _load_config()
    path = _round_dir(round_name) / "checkpoints" / "stage1" / pack.dataset / str(model_year) / f"seed_{seed}.pt"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "xlstm_stage1_checkpoint.v1",
        "config": {
            "d_in": int(pack.values.shape[-1]),
            "d_model": int(cfg["xlstm_hyperparams"]["d_model"]),
            "n_heads": int(cfg["xlstm_hyperparams"]["n_heads"]),
            "dropout": float(cfg["common_hyperparams"]["dropout"]),
            "block_pattern": list(_xlstm_block_pattern(cfg)),
            "target_type": cfg["target"]["target_type"],
        },
        "state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        "scaler": pack.scaler,
        "manifest": {
            "dataset": pack.dataset,
            "seed": int(seed),
            "model_year": int(model_year),
            "train_asof": f"{model_year - 1}-12-31",
            "label_cutoff": f"{model_year - 1}-12-31",
            "serving_start": f"{model_year}-01-01",
            "serving_end": f"{model_year}-12-31",
            "symbol_universe_asof": f"{model_year - 1}-12-31",
            "eligibility_policy": "all_market & non_st & non_suspended & listed_days>=60",
            "scaler_path": "embedded:checkpoint.scaler",
            "label": cfg["target"]["label"],
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            **metrics,
        },
    }
    torch.save(payload, path)
    return path


def _stage1_checkpoint_path(round_name: str, dataset: str, model_year: int, seed: int) -> Path:
    return _round_dir(round_name) / "checkpoints" / "stage1" / dataset / str(model_year) / f"seed_{seed}.pt"


def _load_stage1_warm_state(
    model,
    *,
    pack: FeaturePack,
    model_year: int,
    seed: int,
    round_name: str,
) -> str | None:
    path = _stage1_checkpoint_path(round_name, pack.dataset, model_year - 1, seed)
    if not path.exists():
        return None
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload.get("config", {})
    if int(config.get("d_in", -1)) != int(pack.values.shape[-1]):
        return None
    model.load_state_dict(payload["state_dict"], strict=True)
    return str(path)


def _train_one_stage1_year(
    pack: FeaturePack,
    model_year: int,
    seed: int,
    round_name: str,
    args: argparse.Namespace,
    cfg: dict,
    device: torch.device,
    log_file: Path,
) -> dict:
    _set_runtime_seed(seed + model_year * 100)
    train_idxs, val_idxs = _window_indices(pack, model_year, seq_dataset=pack.dataset)
    if not train_idxs or not val_idxs:
        raise RuntimeError(f"{pack.dataset} year={model_year} train/val 样本为空: train={len(train_idxs)} val={len(val_idxs)}")

    model = Stage1Model(
        d_in=int(pack.values.shape[-1]),
        d_model=int(cfg["xlstm_hyperparams"]["d_model"]),
        n_heads=int(cfg["xlstm_hyperparams"]["n_heads"]),
        dropout=float(cfg["common_hyperparams"]["dropout"]),
        block_pattern=_xlstm_block_pattern(cfg),
    ).to(device)
    warm_start_from = None
    if cfg["common_hyperparams"].get("train_schedule") == "annual_warm_start":
        warm_start_from = _load_stage1_warm_state(
            model,
            pack=pack,
            model_year=model_year,
            seed=seed,
            round_name=round_name,
        )
        if warm_start_from:
            _log(round_name, f"stage1 warm start dataset={pack.dataset} seed={seed} year={model_year} from={warm_start_from}", log_file=log_file)
    optimizer = torch.optim.Adam(model.parameters(), lr=float(cfg["common_hyperparams"]["learning_rate"]))
    use_amp = bool(cfg["xlstm_hyperparams"].get("amp", True)) and device.type == "cuda"
    scaler = _make_grad_scaler(use_amp)
    max_epochs = int(getattr(args, "max_epochs", 0) or cfg["common_hyperparams"]["max_epochs"])
    patience = int(cfg["common_hyperparams"]["early_stop_patience"])
    max_dates = int(getattr(args, "max_dates", 0) or os.environ.get("AQH_XLSTM_DATES_PER_EPOCH", "0") or 0)
    max_symbols = int(getattr(args, "max_symbols", 0) or os.environ.get("AQH_XLSTM_TRAIN_STOCKS", "0") or 0)
    rng = np.random.default_rng(seed + model_year)
    best_state = None
    best_val_rankic = -np.inf
    patience_left = patience
    metrics_path = _round_dir(round_name) / "logs" / "train_metrics.jsonl"
    loss_cfg = cfg["stage1_loss"]
    w_bce = float(loss_cfg.get("loss_bce_weight", 1.0))
    w_nll = float(loss_cfg.get("loss_nll_weight", 0.1))
    w_rankic = float(loss_cfg.get("loss_rankic_weight", 1.0))
    w_mse = float(loss_cfg.get("loss_mse_weight", 0.0))
    w_decorr = float(loss_cfg.get("loss_decorr_weight", 1.0))
    decorr_mode = str(loss_cfg.get("decorr_mode", "disabled_no_stage1_latent_factors"))
    soft_rank_tau = float(loss_cfg.get("soft_rank_tau", 0.1))
    batch_size_dates = _batch_size_dates(cfg)

    for epoch in range(1, max_epochs + 1):
        model.train()
        epoch_idxs = np.asarray(train_idxs)
        rng.shuffle(epoch_idxs)
        if max_dates and len(epoch_idxs) > max_dates:
            epoch_idxs = rng.choice(epoch_idxs, size=max_dates, replace=False)
        total_loss = total_bce = total_nll = total_rank_loss = total_mse = total_decorr = 0.0
        train_batches = train_obs = 0
        last_grad = 0.0
        optimizer_steps = 0
        accumulated_dates = 0
        optimizer.zero_grad(set_to_none=True)
        for idx in epoch_idxs:
            batch = _batch_from_pack(pack, int(idx), rng=rng, max_symbols=max_symbols)
            if batch is None:
                continue
            x_np, y_np, ret_np = batch
            x = torch.from_numpy(x_np).to(device, non_blocking=True)
            y = torch.from_numpy(y_np).to(device, non_blocking=True)
            ret = torch.from_numpy(ret_np).to(device, non_blocking=True)
            with _autocast_context(use_amp):
                score, variance = model(x)
                bce = F.binary_cross_entropy_with_logits(score, y)
                prob = torch.sigmoid(score)
                nll = 0.5 * (torch.log(variance) + (y - prob).pow(2) / variance).mean()
                mse = F.mse_loss(prob, y)
                rankic = _torch_soft_rankic(score, ret, tau=soft_rank_tau)
                rank_loss = -rankic
                if decorr_mode == "score_vs_last_step_input_features":
                    decorr = _decorrelation_penalty(score, x[:, -1, :])
                else:
                    decorr = torch.zeros((), dtype=torch.float32, device=device)
                loss = (
                    w_bce * bce
                    + w_nll * nll
                    + w_rankic * rank_loss
                    + w_mse * mse
                    + w_decorr * decorr
                )
            if not torch.isfinite(loss):
                continue
            scaler.scale(loss / batch_size_dates).backward()
            accumulated_dates += 1
            total_loss += float(loss.detach().cpu())
            total_bce += float(bce.detach().cpu())
            total_nll += float(nll.detach().cpu())
            total_rank_loss += float(rank_loss.detach().cpu()) if torch.isfinite(rank_loss) else 0.0
            total_mse += float(mse.detach().cpu())
            total_decorr += float(decorr.detach().cpu()) if torch.isfinite(decorr) else 0.0
            train_batches += 1
            train_obs += int(len(y_np))
            if accumulated_dates >= batch_size_dates:
                scaler.unscale_(optimizer)
                grad_norm = torch.nn.utils.clip_grad_norm_(
                    model.parameters(),
                    float(cfg["common_hyperparams"]["clip_value"]),
                )
                last_grad = float(grad_norm.detach().cpu()) if torch.is_tensor(grad_norm) else float(grad_norm)
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)
                optimizer_steps += 1
                accumulated_dates = 0
        if accumulated_dates > 0:
            scaler.unscale_(optimizer)
            grad_norm = torch.nn.utils.clip_grad_norm_(
                model.parameters(),
                float(cfg["common_hyperparams"]["clip_value"]),
            )
            last_grad = float(grad_norm.detach().cpu()) if torch.is_tensor(grad_norm) else float(grad_norm)
            scaler.step(optimizer)
            scaler.update()
            optimizer.zero_grad(set_to_none=True)
            optimizer_steps += 1

        val_rankic, val_bce, val_obs = _evaluate_stage1(
            model,
            pack,
            val_idxs,
            device,
            max_symbols=max_symbols,
        )
        improved = np.isfinite(val_rankic) and val_rankic > best_val_rankic
        if improved:
            best_val_rankic = val_rankic
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            patience_left = patience
        else:
            patience_left -= 1
        gpu_mem = int(torch.cuda.max_memory_allocated() / (1024 * 1024)) if torch.cuda.is_available() else 0
        payload = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "phase": "stage1",
            "dataset": pack.dataset,
            "model_year": model_year,
            "seed": seed,
            "epoch": epoch,
            "train_loss_mean": total_loss / max(train_batches, 1),
            "bce_loss_mean": total_bce / max(train_batches, 1),
            "rankic_loss_mean": total_rank_loss / max(train_batches, 1),
            "mse_loss_mean": total_mse / max(train_batches, 1),
            "nll_mean": total_nll / max(train_batches, 1),
            "kl_mean": 0.0,
            "decorr_mean": total_decorr / max(train_batches, 1),
            "train_batches": train_batches,
            "optimizer_steps": optimizer_steps,
            "batch_size_dates": batch_size_dates,
            "train_obs": train_obs,
            "val_obs": val_obs,
            "val_bce": val_bce,
            "val_rankic": val_rankic,
            "best_val_rankic": best_val_rankic,
            "patience_left": patience_left,
            "lr": optimizer.param_groups[0]["lr"],
            "grad_norm": last_grad,
            "gpu_mem_allocated": gpu_mem,
            "gpu_util_sample": _gpu_util_sample(),
            "loss_bce_weight": w_bce,
            "loss_nll_weight": w_nll,
            "loss_rankic_weight": w_rankic,
            "loss_mse_weight": w_mse,
            "loss_decorr_weight": w_decorr,
            "decorr_mode": decorr_mode,
        }
        _append_jsonl(metrics_path, payload)
        _log(
            round_name,
            f"stage1 {pack.dataset} seed={seed} year={model_year} ep={epoch}/{max_epochs} "
            f"loss={payload['train_loss_mean']:.5f} bce={payload['bce_loss_mean']:.5f} "
            f"rank_loss={payload['rankic_loss_mean']:.5f} decorr={payload['decorr_mean']:.5f} "
            f"val_rankic={val_rankic:.5f} best={best_val_rankic:.5f} patience={patience_left}",
            log_file=log_file,
        )
        if patience_left <= 0:
            break

    if best_state:
        model.load_state_dict(best_state)
    ckpt = _save_stage1_checkpoint(
        model,
        pack,
        model_year,
        seed,
        round_name,
        {
            "best_val_rankic": float(best_val_rankic),
            "epochs_ran": int(epoch),
            "warm_start_from": warm_start_from,
        },
    )
    _save_stage1_oos(model, pack, val_idxs, model_year, seed, round_name, device)
    return {
        "dataset": pack.dataset,
        "seed": seed,
        "model_year": model_year,
        "checkpoint": str(ckpt),
        "best_val_rankic": float(best_val_rankic),
        "epochs_ran": int(epoch),
    }


def _torch_corr(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    a = a.float()
    b = b.float()
    mask = torch.isfinite(a) & torch.isfinite(b)
    if int(mask.sum().detach().cpu()) < 3:
        return torch.zeros((), dtype=a.dtype, device=a.device)
    aa = a[mask] - a[mask].mean()
    bb = b[mask] - b[mask].mean()
    denom = torch.sqrt((aa.pow(2).sum() + 1e-8) * (bb.pow(2).sum() + 1e-8))
    return (aa * bb).sum() / denom


def _torch_exact_rank(x: torch.Tensor) -> torch.Tensor:
    order = torch.argsort(x)
    ranks = torch.empty_like(x, dtype=torch.float32)
    ranks[order] = torch.arange(1, x.numel() + 1, dtype=torch.float32, device=x.device)
    return ranks


def _torch_soft_rank(x: torch.Tensor, *, tau: float = 0.1) -> torch.Tensor:
    x = x.float()
    x = (x - x.mean()) / (x.std(unbiased=False) + 1e-6)
    diff = (x.unsqueeze(1) - x.unsqueeze(0)) / max(float(tau), 1e-4)
    return 0.5 + torch.sigmoid(diff).sum(dim=1)


def _torch_soft_rankic(score: torch.Tensor, target_ret: torch.Tensor, *, tau: float = 0.1) -> torch.Tensor:
    score = score.float()
    target_ret = target_ret.float()
    mask = torch.isfinite(score) & torch.isfinite(target_ret)
    if int(mask.sum().detach().cpu()) < 20:
        return torch.zeros((), dtype=torch.float32, device=score.device)
    soft_score_rank = _torch_soft_rank(score[mask], tau=tau)
    with torch.no_grad():
        target_rank = _torch_exact_rank(target_ret[mask])
    return _torch_corr(soft_score_rank, target_rank)


def _decorrelation_penalty(score: torch.Tensor, exposures: torch.Tensor) -> torch.Tensor:
    score = score.float()
    exposures = exposures.float()
    if exposures.ndim == 1:
        exposures = exposures.unsqueeze(-1)
    valid = torch.isfinite(score) & torch.isfinite(exposures).all(dim=1)
    if int(valid.sum().detach().cpu()) < 20:
        return torch.zeros((), dtype=torch.float32, device=score.device)
    s = score[valid]
    x = exposures[valid]
    s = (s - s.mean()) / (s.std(unbiased=False) + 1e-6)
    x = x - x.mean(dim=0, keepdim=True)
    x_std = x.std(dim=0, unbiased=False, keepdim=True)
    keep = x_std.squeeze(0) > 1e-6
    if int(keep.sum().detach().cpu()) == 0:
        return torch.zeros((), dtype=torch.float32, device=score.device)
    x = x[:, keep] / x_std[:, keep]
    corr = (x * s.unsqueeze(1)).mean(dim=0)
    return corr.pow(2).mean()


def _latent_orthogonality_penalty(factors: torch.Tensor) -> torch.Tensor:
    factors = factors.float()
    if factors.ndim != 2 or factors.shape[1] < 2:
        return torch.zeros((), dtype=torch.float32, device=factors.device)
    valid = torch.isfinite(factors).all(dim=1)
    if int(valid.sum().detach().cpu()) < 20:
        return torch.zeros((), dtype=torch.float32, device=factors.device)
    x = factors[valid]
    x = x - x.mean(dim=0, keepdim=True)
    std = x.std(dim=0, unbiased=False, keepdim=True)
    keep = std.squeeze(0) > 1e-6
    k = int(keep.sum().detach().cpu())
    if k < 2:
        return torch.zeros((), dtype=torch.float32, device=factors.device)
    x = x[:, keep] / std[:, keep]
    corr = x.transpose(0, 1).matmul(x) / max(int(x.shape[0]), 1)
    offdiag = corr - torch.diag(torch.diag(corr))
    return offdiag.pow(2).sum() / max(k * (k - 1), 1)


def _save_stage1_oos(model, pack: FeaturePack, idxs: list[int], model_year: int, seed: int, round_name: str, device: torch.device) -> None:
    scores, variances = _predict_stage1(model, pack, idxs, device)
    base = _round_dir(round_name) / "results" / "stage1_oos" / pack.dataset / str(model_year)
    base.mkdir(parents=True, exist_ok=True)
    scores.to_parquet(base / f"seed_{seed}_score.parquet")
    variances.to_parquet(base / f"seed_{seed}_variance.parquet")


def _scope_base(round_name: str, dataset: str, model_year: int, scope: str) -> Path:
    if scope == "oos":
        return _round_dir(round_name) / "results" / "stage1_oos" / dataset / str(model_year)
    if scope == "serving":
        return _round_dir(round_name) / "results" / "stage1_serving" / dataset / str(model_year)
    raise ValueError(f"unknown stage1 export scope: {scope}")


def _weak_scope_base(round_name: str, dataset: str, model_year: int, scope: str) -> Path:
    if scope == "oos":
        return _round_dir(round_name) / "results" / "stage1_oos_weak" / dataset / str(model_year)
    if scope == "serving":
        return _round_dir(round_name) / "results" / "stage1_serving_weak" / dataset / str(model_year)
    raise ValueError(f"unknown stage1 export scope: {scope}")


def _date_span(pack: FeaturePack, idxs: list[int]) -> tuple[str | None, str | None]:
    if not idxs:
        return None, None
    dates = pd.DatetimeIndex(pack.dates[idxs])
    return str(pd.Timestamp(dates.min()).date()), str(pd.Timestamp(dates.max()).date())


def _save_stage1_a9_scope(
    model,
    payload: dict,
    checkpoint_path: Path,
    pack: FeaturePack,
    idxs: list[int],
    model_year: int,
    seed: int,
    round_name: str,
    device: torch.device,
    *,
    scope: str,
    include_weak: bool = True,
    overwrite: bool = False,
) -> dict:
    if not idxs:
        return {
            "status": "no_dates",
            "scope": scope,
            "dataset": pack.dataset,
            "seed": int(seed),
            "model_year": int(model_year),
        }
    base = _scope_base(round_name, pack.dataset, model_year, scope)
    weak_base = _weak_scope_base(round_name, pack.dataset, model_year, scope)
    score_path = base / f"seed_{seed}_score.parquet"
    var_path = base / f"seed_{seed}_variance.parquet"
    meta_path = base / f"seed_{seed}_a9_meta.json"
    weak_path = weak_base / f"seed_{seed}_weak.parquet"
    weak_meta_path = weak_base / f"seed_{seed}_meta.json"
    need_score = overwrite or not (score_path.exists() and var_path.exists())
    need_weak = bool(include_weak) and (overwrite or not weak_path.exists())
    if not need_score and not need_weak:
        return {
            "status": "cached",
            "scope": scope,
            "dataset": pack.dataset,
            "seed": int(seed),
            "model_year": int(model_year),
            "score_path": str(score_path),
            "variance_path": str(var_path),
            "weak_path": str(weak_path) if include_weak else None,
        }

    date_start, date_end = _date_span(pack, idxs)
    manifest = dict(payload.get("manifest") or {})
    weak_meta = {
        "checkpoint_path": str(checkpoint_path),
        "train_asof": manifest.get("train_asof"),
        "serving_start": date_start,
        "serving_end": date_end,
        "model_year": int(model_year),
        "dataset": pack.dataset,
        "seed": int(seed),
        "scope": scope,
    }
    start_ts = time.time()
    scores, variances, weak_payload = _predict_stage1_outputs(
        model,
        pack,
        idxs,
        device,
        weak_path=weak_path if need_weak else None,
        weak_meta=weak_meta if need_weak else None,
    )
    base.mkdir(parents=True, exist_ok=True)
    if need_score:
        scores.to_parquet(score_path)
        variances.to_parquet(var_path)
    out = {
        "schema_version": "xlstm_stage1_a9_export.v1",
        "status": "done",
        "round": round_name,
        "scope": scope,
        "dataset": pack.dataset,
        "seed": int(seed),
        "model_year": int(model_year),
        "checkpoint": str(checkpoint_path),
        "score_path": str(score_path),
        "variance_path": str(var_path),
        "weak_path": str(weak_path) if include_weak else None,
        "weak_written": bool(need_weak),
        "score_written": bool(need_score),
        "n_dates": int(len(scores.index)),
        "n_symbols": int(len(scores.columns)),
        "date_start": date_start,
        "date_end": date_end,
        "checkpoint_manifest": manifest,
        "elapsed_sec": float(time.time() - start_ts),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        **(weak_payload or {}),
    }
    _write_json(meta_path, out)
    if include_weak:
        weak_base.mkdir(parents=True, exist_ok=True)
        _write_json(weak_meta_path, out)
    return out


def _save_stage1_serving(
    model,
    pack: FeaturePack,
    idxs: list[int],
    model_year: int,
    seed: int,
    round_name: str,
    device: torch.device,
    *,
    checkpoint_path: Path,
    overwrite: bool = False,
) -> dict:
    base = _stage1_serving_base(round_name, pack.dataset, model_year)
    score_path = base / f"seed_{seed}_score.parquet"
    var_path = base / f"seed_{seed}_variance.parquet"
    meta_path = base / f"seed_{seed}_meta.json"
    if score_path.exists() and var_path.exists() and not overwrite:
        return {
            "status": "cached",
            "dataset": pack.dataset,
            "seed": int(seed),
            "model_year": int(model_year),
            "score_path": str(score_path),
            "variance_path": str(var_path),
        }
    if not idxs:
        raise RuntimeError(f"serving year={model_year} dataset={pack.dataset} 没有可推理日期")
    start_ts = time.time()
    scores, variances = _predict_stage1(model, pack, idxs, device)
    base.mkdir(parents=True, exist_ok=True)
    scores.to_parquet(score_path)
    variances.to_parquet(var_path)
    payload = {
        "schema_version": "xlstm_stage1_serving_cache.v1",
        "status": "done",
        "round": round_name,
        "dataset": pack.dataset,
        "seed": int(seed),
        "model_year": int(model_year),
        "checkpoint": str(checkpoint_path),
        "score_path": str(score_path),
        "variance_path": str(var_path),
        "n_dates": int(len(scores.index)),
        "n_symbols": int(len(scores.columns)),
        "date_start": str(pd.Timestamp(scores.index.min()).date()) if len(scores.index) else None,
        "date_end": str(pd.Timestamp(scores.index.max()).date()) if len(scores.index) else None,
        "elapsed_sec": float(time.time() - start_ts),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    _write_json(meta_path, payload)
    return payload


def cmd_cache_stage1_serving(args: argparse.Namespace) -> int:
    cfg = _load_config()
    _configure_torch_runtime(cfg)
    device = _device_from_arg(args.device)
    datasets = _datasets_from_arg(args.datasets)
    seeds = _seeds_from_arg(args.seeds, cfg)
    years = _years_from_args(args)
    rows: list[dict] = []
    for dataset in datasets:
        cache_dir = _round_dir(args.round) / "cache" / "feature_pack" / dataset
        _log(args.round, f"stage1 serving cache load feature pack dataset={dataset} cache_dir={cache_dir}")
        pack = build_feature_pack(dataset, cache_dir=cache_dir)
        for model_year in years:
            idxs = _serving_indices_for_year(pack, model_year)
            _log(
                args.round,
                f"stage1 serving cache dataset={dataset} year={model_year} dates={len(idxs)} seeds={seeds} device={device}",
            )
            for seed in seeds:
                base = _stage1_serving_base(args.round, dataset, model_year)
                score_path = base / f"seed_{seed}_score.parquet"
                var_path = base / f"seed_{seed}_variance.parquet"
                if score_path.exists() and var_path.exists() and not bool(args.overwrite):
                    rows.append({
                        "status": "cached",
                        "dataset": dataset,
                        "seed": int(seed),
                        "model_year": int(model_year),
                        "score_path": str(score_path),
                        "variance_path": str(var_path),
                    })
                    continue
                model, _payload, checkpoint_path = _load_stage1_model_for_inference(
                    args.round,
                    dataset,
                    model_year,
                    seed,
                    device,
                )
                try:
                    row = _save_stage1_serving(
                        model,
                        pack,
                        idxs,
                        model_year,
                        seed,
                        args.round,
                        device,
                        checkpoint_path=checkpoint_path,
                        overwrite=bool(args.overwrite),
                    )
                    rows.append(row)
                finally:
                    del model
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
    status = {
        "schema_version": "xlstm_stage1_serving_cache_status.v1",
        "status": "done",
        "round": args.round,
        "years": years,
        "datasets": datasets,
        "seeds": seeds,
        "device": str(device),
        "rows": rows,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    out = _round_dir(args.round) / "logs" / "cache_stage1_serving_status.json"
    _write_json(out, status)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def _scopes_from_arg(value: str) -> list[str]:
    raw = str(value or "oos,serving").strip()
    scopes: list[str] = []
    for part in raw.split(","):
        scope = part.strip().lower()
        if not scope:
            continue
        if scope == "all":
            scopes.extend(["oos", "serving"])
            continue
        if scope not in {"oos", "serving"}:
            raise ValueError(f"未知 A9 export scope={scope}; allowed=oos,serving,all")
        scopes.append(scope)
    return sorted(dict.fromkeys(scopes), key=["oos", "serving"].index)


def cmd_export_stage1_a9(args: argparse.Namespace) -> int:
    cfg = _load_config()
    _configure_torch_runtime(cfg)
    device = _device_from_arg(args.device)
    datasets = _datasets_from_arg(args.datasets)
    seeds = _seeds_from_arg(args.seeds, cfg)
    years = _years_from_args(args)
    scopes = _scopes_from_arg(args.scope)
    rows: list[dict] = []
    strict = bool(args.strict)
    include_weak = not bool(args.no_weak)
    for dataset in datasets:
        cache_dir = _round_dir(args.round) / "cache" / "feature_pack" / dataset
        _log(args.round, f"A9 export load feature pack dataset={dataset} cache_dir={cache_dir}")
        pack = build_feature_pack(dataset, cache_dir=cache_dir)
        scope_indices: dict[tuple[str, int], list[int]] = {}
        for model_year in years:
            if "oos" in scopes:
                _train_idxs, val_idxs = _window_indices(pack, model_year, seq_dataset=pack.dataset)
                scope_indices[("oos", model_year)] = val_idxs
            if "serving" in scopes:
                scope_indices[("serving", model_year)] = _serving_indices_for_year(pack, model_year)
            for seed in seeds:
                try:
                    model, payload, checkpoint_path = _load_stage1_model_for_inference(
                        args.round,
                        dataset,
                        model_year,
                        seed,
                        device,
                    )
                except FileNotFoundError as exc:
                    row = {
                        "status": "missing_checkpoint",
                        "dataset": dataset,
                        "seed": int(seed),
                        "model_year": int(model_year),
                        "error": str(exc),
                    }
                    rows.append(row)
                    _log(args.round, f"A9 export skip missing checkpoint dataset={dataset} seed={seed} year={model_year}")
                    if strict:
                        raise
                    continue
                try:
                    for scope in scopes:
                        idxs = scope_indices[(scope, model_year)]
                        row = _save_stage1_a9_scope(
                            model,
                            payload,
                            checkpoint_path,
                            pack,
                            idxs,
                            model_year,
                            seed,
                            args.round,
                            device,
                            scope=scope,
                            include_weak=include_weak,
                            overwrite=bool(args.overwrite),
                        )
                        rows.append(row)
                        _log(
                            args.round,
                            f"A9 export {row['status']} scope={scope} dataset={dataset} "
                            f"seed={seed} year={model_year} weak={include_weak}",
                        )
                finally:
                    del model
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
    status = {
        "schema_version": "xlstm_stage1_a9_export_status.v1",
        "status": "done",
        "round": args.round,
        "years": years,
        "datasets": datasets,
        "seeds": seeds,
        "scopes": scopes,
        "include_weak": include_weak,
        "device": str(device),
        "rows": rows,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    out = _round_dir(args.round) / "logs" / "export_stage1_a9_status.json"
    _write_json(out, status)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def cmd_train_stage1(args: argparse.Namespace) -> int:
    _guard_training_allowed()
    cfg = _load_config()
    _configure_torch_runtime(cfg)
    log_file = _round_dir(args.round) / "logs" / f"train_{args.dataset}_seed{args.seed}.log"
    cache_dir = _round_dir(args.round) / "cache" / "feature_pack" / args.dataset
    _log(args.round, f"load feature pack dataset={args.dataset} cache_dir={cache_dir}", log_file=log_file)
    pack = build_feature_pack(args.dataset, cache_dir=cache_dir)
    device = _torch_device()
    years = _years_from_args(args)
    rows = []
    for model_year in years:
        rows.append(_train_one_stage1_year(pack, model_year, args.seed, args.round, args, cfg, device, log_file))
    status = {
        "status": "done",
        "phase": "stage1",
        "dataset": args.dataset,
        "seed": args.seed,
        "round": args.round,
        "device": str(device),
        "torch_version": torch.__version__,
        "cuda_available": torch.cuda.is_available(),
        "years": years,
        "rows": rows,
    }
    out = _round_dir(args.round) / "logs" / f"train_{args.dataset}_seed{args.seed}_status.json"
    _write_json(out, status)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def _load_oos_for_year(round_name: str, model_year: int, label_pack: LabelPack) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    score_map: dict[str, pd.DataFrame] = {}
    var_map: dict[str, pd.DataFrame] = {}
    seeds = _load_config()["common_hyperparams"]["seeds"]
    for dataset in FM.DATASETS:
        score_frames = []
        var_frames = []
        for seed in seeds:
            base = _round_dir(round_name) / "results" / "stage1_oos" / dataset / str(model_year)
            score_path = base / f"seed_{seed}_score.parquet"
            var_path = base / f"seed_{seed}_variance.parquet"
            if not score_path.exists() or not var_path.exists():
                raise FileNotFoundError(f"缺少 Stage-1 OOS: {score_path} / {var_path}")
            score_frames.append(pd.read_parquet(score_path))
            var_frames.append(pd.read_parquet(var_path))
        score_map[dataset] = sum(score_frames[1:], score_frames[0]) / len(score_frames)
        var_map[dataset] = sum(var_frames[1:], var_frames[0]) / len(var_frames)
    return score_map, var_map


def _load_serving_for_year(
    round_name: str,
    model_year: int,
    label_pack: LabelPack,
    *,
    seeds: list[int] | None = None,
) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    score_map: dict[str, pd.DataFrame] = {}
    var_map: dict[str, pd.DataFrame] = {}
    cfg = _load_config()
    seed_list = seeds if seeds is not None else [int(seed) for seed in cfg["common_hyperparams"]["seeds"]]
    for dataset in FM.DATASETS:
        score_frames: list[pd.DataFrame] = []
        var_frames: list[pd.DataFrame] = []
        for seed in seed_list:
            base = _stage1_serving_base(round_name, dataset, model_year)
            score_path = base / f"seed_{seed}_score.parquet"
            var_path = base / f"seed_{seed}_variance.parquet"
            if not score_path.exists() or not var_path.exists():
                raise FileNotFoundError(
                    f"缺少 Stage-1 serving cache: {score_path} / {var_path}; "
                    f"先运行 cache-stage1-serving --round {round_name} --years {model_year}"
                )
            score_frames.append(pd.read_parquet(score_path))
            var_frames.append(pd.read_parquet(var_path))
        index = score_frames[0].index
        columns = score_frames[0].columns
        score_frames = [frame.reindex(index=index, columns=columns) for frame in score_frames]
        var_frames = [frame.reindex(index=index, columns=columns) for frame in var_frames]
        mean_score = sum(score_frames[1:], score_frames[0]) / len(score_frames)
        mean_var = sum(var_frames[1:], var_frames[0]) / len(var_frames)
        if len(score_frames) > 1:
            score_stack = np.stack([frame.to_numpy(dtype=np.float32) for frame in score_frames], axis=0)
            score_dispersion = pd.DataFrame(
                np.nanvar(score_stack, axis=0),
                index=index,
                columns=columns,
            )
        else:
            score_dispersion = pd.DataFrame(0.0, index=index, columns=columns)
        score_map[dataset] = mean_score
        var_map[dataset] = mean_var + score_dispersion
    return score_map, var_map


def _rank_pct_np(x: np.ndarray) -> np.ndarray:
    return pd.Series(x).rank(pct=True).to_numpy(dtype=np.float32)


def _stage2_date_input(
    label_pack: LabelPack,
    idx: int,
    score_map: dict[str, pd.DataFrame],
    var_map: dict[str, pd.DataFrame],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[str]] | None:
    dt = label_pack.dates[idx]
    cols = label_pack.symbols
    valid = label_pack.tradeable[idx] & np.isfinite(label_pack.labels[idx]) & np.isfinite(label_pack.forward_returns[idx])
    scores = []
    variances = []
    for dataset in FM.DATASETS:
        if dt not in score_map[dataset].index:
            return None
        s = score_map[dataset].loc[dt].reindex(cols).to_numpy(dtype=np.float32)
        v = var_map[dataset].loc[dt].reindex(cols).to_numpy(dtype=np.float32)
        valid &= np.isfinite(s) & np.isfinite(v)
        scores.append(_rank_pct_np(s))
        variances.append(np.clip(v, 1e-4, np.inf))
    if not valid.any():
        return None
    symbols = np.asarray(cols, dtype=object)[valid].astype(str).tolist()
    return (
        np.stack(scores, axis=-1)[valid],
        np.stack(variances, axis=-1)[valid],
        label_pack.labels[idx][valid],
        label_pack.forward_returns[idx][valid],
        symbols,
    )


def _stage2_date_batch(
    label_pack: LabelPack,
    idx: int,
    score_map: dict[str, pd.DataFrame],
    var_map: dict[str, pd.DataFrame],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    item = _stage2_date_input(label_pack, idx, score_map, var_map)
    if item is None:
        return None
    scores, variances, labels, forward_returns, _symbols = item
    return scores, variances, labels, forward_returns


def _train_stage2_year(model_year: int, round_name: str, label_pack: LabelPack, args: argparse.Namespace, cfg: dict, device: torch.device) -> dict:
    _set_runtime_seed(9000 + model_year)
    score_map, var_map = _load_oos_for_year(round_name, model_year, label_pack)
    _train_idxs, val_idxs = _window_indices(label_pack, model_year, seq_dataset=None)
    if not val_idxs:
        raise RuntimeError(f"Stage-2 year={model_year} OOS 训练样本为空")
    model = FactorVAEAggregator(
        n_inputs=3,
        latent_dim=int(cfg["stage2_factorvae"]["K_syn"]),
        hidden_dim=32,
    ).to(device)
    warm_start_from = None
    prev_stage2 = _round_dir(round_name) / "checkpoints" / "stage2" / str(model_year - 1) / "factorvae.pt"
    if cfg["common_hyperparams"].get("train_schedule") == "annual_warm_start" and prev_stage2.exists():
        payload = torch.load(prev_stage2, map_location="cpu", weights_only=False)
        model.load_state_dict(payload["state_dict"], strict=True)
        warm_start_from = str(prev_stage2)
        _log(round_name, f"stage2 warm start year={model_year} from={warm_start_from}", log_file=_round_dir(round_name) / "logs" / "train_stage2.log")
    optimizer = torch.optim.Adam(model.parameters(), lr=float(cfg["common_hyperparams"]["learning_rate"]))
    max_epochs = int(getattr(args, "max_epochs", 0) or cfg["common_hyperparams"]["max_epochs"])
    patience = int(cfg["common_hyperparams"]["early_stop_patience"])
    rng = np.random.default_rng(7000 + model_year)
    best_state = None
    best_rankic = -np.inf
    patience_left = patience
    metrics_path = _round_dir(round_name) / "logs" / "train_metrics.jsonl"
    log_file = _round_dir(round_name) / "logs" / "train_stage2.log"
    stage2_cfg = cfg["stage2_factorvae"]
    w_bce = float(stage2_cfg.get("loss_bce_weight", 1.0))
    w_rankic = float(stage2_cfg.get("loss_rankic_weight", 1.0))
    w_decorr = float(stage2_cfg.get("delta_decorr", 1.0))
    decorr_mode = str(stage2_cfg.get("decorr_mode", "latent_component_offdiag_corr"))
    soft_rank_tau = float(cfg["stage1_loss"].get("soft_rank_tau", 0.1))
    batch_size_dates = _batch_size_dates(cfg)

    for epoch in range(1, max_epochs + 1):
        model.train()
        epoch_idxs = np.asarray(val_idxs)
        rng.shuffle(epoch_idxs)
        total_loss = total_bce = total_rank_loss = total_decorr = 0.0
        train_batches = train_obs = 0
        last_grad = 0.0
        optimizer_steps = 0
        accumulated_dates = 0
        corrs = []
        optimizer.zero_grad(set_to_none=True)
        for idx in epoch_idxs:
            batch = _stage2_date_batch(label_pack, int(idx), score_map, var_map)
            if batch is None:
                continue
            scores_np, var_np, y_np, ret_np = batch
            scores = torch.from_numpy(scores_np).to(device, non_blocking=True)
            variances = torch.from_numpy(var_np).to(device, non_blocking=True)
            y = torch.from_numpy(y_np.astype(np.float32)).to(device, non_blocking=True)
            ret = torch.from_numpy(ret_np.astype(np.float32)).to(device, non_blocking=True)
            pred_payload = model(scores, variances, return_components=True)
            pred, latent_components = pred_payload
            bce = F.binary_cross_entropy_with_logits(pred, y)
            rank_loss = -_torch_soft_rankic(pred, ret, tau=soft_rank_tau)
            if decorr_mode == "combined_score_vs_stage1_scores":
                decorr = _decorrelation_penalty(pred, scores)
            else:
                decorr = _latent_orthogonality_penalty(latent_components)
            loss = w_bce * bce + w_rankic * rank_loss + w_decorr * decorr
            if not torch.isfinite(loss):
                continue
            (loss / batch_size_dates).backward()
            accumulated_dates += 1
            pred_np = pred.detach().cpu().numpy()
            corrs.append(_rank_corr(pred_np, ret_np))
            total_loss += float(loss.detach().cpu())
            total_bce += float(bce.detach().cpu())
            total_rank_loss += float(rank_loss.detach().cpu()) if torch.isfinite(rank_loss) else 0.0
            total_decorr += float(decorr.detach().cpu()) if torch.isfinite(decorr) else 0.0
            train_batches += 1
            train_obs += int(len(y_np))
            if accumulated_dates >= batch_size_dates:
                grad_norm = torch.nn.utils.clip_grad_norm_(model.parameters(), float(cfg["common_hyperparams"]["clip_value"]))
                last_grad = float(grad_norm.detach().cpu()) if torch.is_tensor(grad_norm) else float(grad_norm)
                optimizer.step()
                optimizer.zero_grad(set_to_none=True)
                optimizer_steps += 1
                accumulated_dates = 0
        if accumulated_dates > 0:
            grad_norm = torch.nn.utils.clip_grad_norm_(model.parameters(), float(cfg["common_hyperparams"]["clip_value"]))
            last_grad = float(grad_norm.detach().cpu()) if torch.is_tensor(grad_norm) else float(grad_norm)
            optimizer.step()
            optimizer.zero_grad(set_to_none=True)
            optimizer_steps += 1
        clean_corrs = [c for c in corrs if np.isfinite(c)]
        val_rankic = float(np.mean(clean_corrs)) if clean_corrs else float("nan")
        improved = np.isfinite(val_rankic) and val_rankic > best_rankic
        if improved:
            best_rankic = val_rankic
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            patience_left = patience
        else:
            patience_left -= 1
        payload = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "phase": "stage2",
            "dataset": "stage2",
            "model_year": model_year,
            "seed": -1,
            "epoch": epoch,
            "train_loss_mean": total_loss / max(train_batches, 1),
            "bce_loss_mean": total_bce / max(train_batches, 1),
            "rankic_loss_mean": total_rank_loss / max(train_batches, 1),
            "mse_loss_mean": 0.0,
            "nll_mean": 0.0,
            "kl_mean": 0.0,
            "decorr_mean": total_decorr / max(train_batches, 1),
            "train_batches": train_batches,
            "optimizer_steps": optimizer_steps,
            "batch_size_dates": batch_size_dates,
            "train_obs": train_obs,
            "val_rankic": val_rankic,
            "best_val_rankic": best_rankic,
            "patience_left": patience_left,
            "lr": optimizer.param_groups[0]["lr"],
            "grad_norm": last_grad,
            "gpu_mem_allocated": int(torch.cuda.max_memory_allocated() / (1024 * 1024)) if torch.cuda.is_available() else 0,
            "gpu_util_sample": _gpu_util_sample(),
            "loss_bce_weight": w_bce,
            "loss_rankic_weight": w_rankic,
            "loss_decorr_weight": w_decorr,
            "decorr_mode": decorr_mode,
        }
        _append_jsonl(metrics_path, payload)
        _log(
            round_name,
            f"stage2 year={model_year} ep={epoch}/{max_epochs} "
            f"loss={payload['train_loss_mean']:.5f} bce={payload['bce_loss_mean']:.5f} "
            f"rank_loss={payload['rankic_loss_mean']:.5f} decorr={payload['decorr_mean']:.5f} "
            f"val_rankic={val_rankic:.5f}",
            log_file=log_file,
        )
        if patience_left <= 0:
            break
    if best_state:
        model.load_state_dict(best_state)
    path = _round_dir(round_name) / "checkpoints" / "stage2" / str(model_year) / "factorvae.pt"
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({
        "schema_version": "xlstm_stage2_checkpoint.v1",
        "config": {
            "n_inputs": 3,
            "latent_dim": int(cfg["stage2_factorvae"]["K_syn"]),
            "hidden_dim": 32,
            "decorr_mode": decorr_mode,
        },
        "state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        "manifest": {
            "model_year": int(model_year),
            "train_asof": f"{model_year - 1}-12-31",
            "label_cutoff": f"{model_year - 1}-12-31",
            "serving_start": f"{model_year}-01-01",
            "serving_end": f"{model_year}-12-31",
            "label": cfg["target"]["label"],
            "best_val_rankic": float(best_rankic),
            "epochs_ran": int(epoch),
            "warm_start_from": warm_start_from,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
        },
    }, path)
    return {
        "model_year": model_year,
        "checkpoint": str(path),
        "best_val_rankic": float(best_rankic),
        "epochs_ran": int(epoch),
        "warm_start_from": warm_start_from,
    }


def cmd_train_stage2(args: argparse.Namespace) -> int:
    _guard_training_allowed()
    cfg = _load_config()
    _configure_torch_runtime(cfg)
    device = _torch_device()
    label_pack = build_label_pack()
    rows = []
    for model_year in _years_from_args(args):
        rows.append(_train_stage2_year(model_year, args.round, label_pack, args, cfg, device))
    status = {"status": "done", "phase": "stage2", "round": args.round, "rows": rows}
    out = _round_dir(args.round) / "logs" / "train_stage2_status.json"
    _write_json(out, status)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def _run_subprocess(cmd: list[str], *, cwd: Path, env: dict[str, str], log_path: Path) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(f"$ {' '.join(cmd)}\n")
        f.flush()
        proc = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdout=f, stderr=subprocess.STDOUT, text=True)
        return int(proc.wait())


def _write_year_ready(round_name: str, year: int, payload: dict) -> Path:
    path = _round_dir(round_name) / "logs" / f"year_{year}_ready.json"
    payload = {
        "status": "ready_for_local_smoke",
        "year": int(year),
        "round": round_name,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "approval_flag": f"logs/year_{year}_approved.flag",
        "halt_flag": f"logs/year_{year}_halt.flag",
        **payload,
    }
    _write_json(path, payload)
    return path


def _wait_for_year_approval(round_name: str, year: int) -> None:
    log_dir = _round_dir(round_name) / "logs"
    approved = log_dir / f"year_{year}_approved.flag"
    halt = log_dir / f"year_{year}_halt.flag"
    _log(round_name, f"year={year} waiting for local smoke approval: {approved}")
    while True:
        if halt.exists():
            raise RuntimeError(f"year={year} halted by local smoke gate: {halt}")
        if approved.exists():
            _log(round_name, f"year={year} approved by local smoke gate")
            return
        time.sleep(30)


def _close_proc_log(proc: subprocess.Popen) -> None:
    try:
        proc._aqh_log_file.close()  # type: ignore[attr-defined]
    except Exception:
        pass


def _poll_annual_checks(round_name: str, checks: list[dict], *, fail_fast: bool = True) -> None:
    still_running: list[dict] = []
    for item in checks:
        proc: subprocess.Popen = item["proc"]
        ret = proc.poll()
        if ret is None:
            still_running.append(item)
            continue
        _close_proc_log(proc)
        year = int(item["year"])
        log_path = item.get("log_path", "")
        if ret != 0:
            message = f"annual check failed year={year} exit={ret} log={log_path}"
            _log(round_name, message)
            if fail_fast:
                checks[:] = still_running
                raise RuntimeError(message)
        else:
            _log(round_name, f"annual check finished year={year} exit=0 log={log_path}")
    checks[:] = still_running


def _wait_annual_checks(round_name: str, checks: list[dict]) -> None:
    while checks:
        _poll_annual_checks(round_name, checks, fail_fast=True)
        if checks:
            time.sleep(10)


def _terminate_running_processes(running: dict[subprocess.Popen, dict]) -> None:
    for proc in list(running):
        if proc.poll() is None:
            proc.terminate()
    deadline = time.time() + 30
    for proc in list(running):
        while proc.poll() is None and time.time() < deadline:
            time.sleep(1)
        if proc.poll() is None:
            proc.kill()
        _close_proc_log(proc)


def _task_key(task: dict) -> tuple[str, int]:
    return str(task["dataset"]), int(task["seed"])


def _sample_in_quick_gate_cfg(cfg: dict) -> dict:
    gate = cfg["featurize"].get("sample_in_quick_gate", {})
    return {
        "enabled": bool(gate.get("enabled", False)),
        "sample_size": int(gate.get("sample_size", 5)),
        "selection_seed": str(gate.get("selection_seed", "20260621")),
        "min_mean_best_val_rankic": float(gate.get("min_mean_best_val_rankic", 0.20)),
        "target_oos_rankic": float(gate.get("target_oos_rankic", 0.16)),
        "oos_gap_low": float(gate.get("oos_gap_low", 0.50)),
        "oos_gap_high": float(gate.get("oos_gap_high", 0.66)),
        "ensemble_gain_low": float(gate.get("ensemble_gain_low", 0.15)),
        "ensemble_gain_high": float(gate.get("ensemble_gain_high", 0.20)),
    }


def _sample_in_quick_gate_split(
    round_name: str,
    year: int,
    plan: dict,
    cfg: dict,
) -> tuple[list[dict], list[dict], dict]:
    gate = _sample_in_quick_gate_cfg(cfg)
    tasks = list(plan["tasks"])
    if not gate["enabled"]:
        return [], tasks, gate
    sample_size = min(max(1, gate["sample_size"]), len(tasks))
    by_key = {_task_key(task): task for task in tasks}
    keys = list(by_key.keys())
    rng = random.Random(f"{gate['selection_seed']}:{round_name}:{year}:v1")
    selected_keys = rng.sample(keys, sample_size)
    selected_set = set(selected_keys)
    selected = [by_key[key] for key in selected_keys]
    remaining = [task for task in tasks if _task_key(task) not in selected_set]
    return selected, remaining, {
        **gate,
        "selected_keys": [[dataset, seed] for dataset, seed in selected_keys],
        "total_tasks": len(tasks),
        "remaining_tasks": len(remaining),
    }


def _load_stage1_status(round_name: str, dataset: str, seed: int, year: int) -> dict:
    path = _round_dir(round_name) / "logs" / f"train_{dataset}_seed{seed}_status.json"
    if not path.exists():
        raise FileNotFoundError(f"stage1 status missing: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("status") != "done":
        raise RuntimeError(f"stage1 status not done: {path}")
    for row in payload.get("rows", []):
        if int(row.get("model_year", -1)) == int(year):
            return row
    raise RuntimeError(f"stage1 status has no row for year={year}: {path}")


def _evaluate_sample_in_quick_gate(round_name: str, year: int, selected_tasks: list[dict], cfg: dict) -> dict:
    gate = _sample_in_quick_gate_cfg(cfg)
    rows = []
    vals = []
    for task in selected_tasks:
        row = _load_stage1_status(round_name, task["dataset"], int(task["seed"]), year)
        best = float(row["best_val_rankic"])
        vals.append(best)
        rows.append({
            "dataset": task["dataset"],
            "seed": int(task["seed"]),
            "best_val_rankic": best,
            "epochs_ran": int(row.get("epochs_ran", 0)),
            "checkpoint": row.get("checkpoint"),
        })
    mean_rankic = float(np.mean(vals)) if vals else float("nan")
    target = gate["target_oos_rankic"]
    derived_threshold_low = target / (gate["oos_gap_high"] * (1.0 + gate["ensemble_gain_high"]))
    derived_threshold_high = target / (gate["oos_gap_low"] * (1.0 + gate["ensemble_gain_low"]))
    threshold = max(gate["min_mean_best_val_rankic"], derived_threshold_low)
    status = "pass" if np.isfinite(mean_rankic) and mean_rankic >= threshold else "fail"
    payload = {
        "schema_version": "xlstm_sample_in_quick_gate.v1",
        "status": status,
        "round": round_name,
        "year": int(year),
        "sample_size": len(selected_tasks),
        "selection_seed": gate["selection_seed"],
        "selected_tasks": rows,
        "mean_best_val_rankic": mean_rankic,
        "threshold": float(threshold),
        "configured_min_mean_best_val_rankic": gate["min_mean_best_val_rankic"],
        "derived_threshold_low": float(derived_threshold_low),
        "derived_threshold_high": float(derived_threshold_high),
        "target_oos_rankic": target,
        "oos_gap_range": [gate["oos_gap_low"], gate["oos_gap_high"]],
        "ensemble_gain_range": [gate["ensemble_gain_low"], gate["ensemble_gain_high"]],
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    out = _round_dir(round_name) / "logs" / f"sample_in_quick_gate_{year}.json"
    _write_json(out, payload)
    return payload


def _run_stage1_group(
    args: argparse.Namespace,
    cfg: dict,
    concurrency: int,
    annual_checks: list[dict] | None = None,
    tasks: list[dict] | None = None,
) -> None:
    plan = build_task_plan(args.round)
    queue = list(tasks if tasks is not None else plan["tasks"])
    running: dict[subprocess.Popen, dict] = {}
    env_base = os.environ.copy()
    env_base["AQH_XLSTM_ALLOW_TRAINING"] = "1"
    env_base["PYTHONUNBUFFERED"] = "1"
    log_dir = _round_dir(args.round) / "logs"
    while queue or running:
        while queue and len(running) < concurrency:
            task = queue.pop(0)
            cmd = [
                sys.executable,
                str(Path(__file__).relative_to(ROOT)),
                "train-stage1",
                "--round",
                args.round,
                "--dataset",
                task["dataset"],
                "--seed",
                str(task["seed"]),
            ]
            if args.years:
                cmd.extend(["--years", args.years])
            if args.max_epochs:
                cmd.extend(["--max-epochs", str(args.max_epochs)])
            if args.max_dates:
                cmd.extend(["--max-dates", str(args.max_dates)])
            if args.max_symbols:
                cmd.extend(["--max-symbols", str(args.max_symbols)])
            log_path = log_dir / f"train_{task['dataset']}_seed{task['seed']}.log"
            f = log_path.open("a", encoding="utf-8")
            f.write(f"$ {' '.join(cmd)}\n")
            f.flush()
            proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env_base, stdout=f, stderr=subprocess.STDOUT, text=True)
            proc._aqh_log_file = f  # type: ignore[attr-defined]
            running[proc] = task
            _log(args.round, f"started {task['task_id']} pid={proc.pid}")
        time.sleep(5)
        if annual_checks:
            try:
                _poll_annual_checks(args.round, annual_checks, fail_fast=True)
            except RuntimeError:
                _terminate_running_processes(running)
                raise
        for proc in list(running):
            ret = proc.poll()
            if ret is None:
                continue
            task = running.pop(proc)
            _close_proc_log(proc)
            if ret != 0:
                raise RuntimeError(f"stage1 task failed: {task['task_id']} exit={ret}")
            _log(args.round, f"finished {task['task_id']} exit={ret}")


def _run_score_and_backtest(args: argparse.Namespace) -> None:
    env = os.environ.copy()
    round_dir = _round_dir(args.round)
    env["AQH_XLSTM_ROUND_DIR"] = str(round_dir)
    env["AQH_XLSTM_CHECKPOINT_DIR"] = str(round_dir / "checkpoints")
    run_factor = ROOT / "agent" / "skills" / "factor" / "backtest" / "scripts" / "run_factor.py"
    run_backtest = ROOT / "agent" / "skills" / "factor" / "backtest" / "scripts" / "run_backtest.py"
    log_dir = round_dir / "logs"
    cmd_factor = [
        sys.executable,
        str(run_factor.relative_to(ROOT)),
        "--factor-py",
        str(FACTOR_PY.relative_to(ROOT)),
        "--round-dir",
        str(round_dir.relative_to(ROOT)),
        "--spec-md",
        str(SPEC_MD.relative_to(ROOT)),
        "--overwrite",
        "--progress-every",
        "20",
    ]
    ret = _run_subprocess(cmd_factor, cwd=ROOT, env=env, log_path=log_dir / "run_factor.log")
    if ret != 0:
        raise RuntimeError(f"run_factor failed exit={ret}")
    cmd_bt = [
        sys.executable,
        str(run_backtest.relative_to(ROOT)),
        "--round-dir",
        str(round_dir.relative_to(ROOT)),
        "--factor-py",
        str(FACTOR_PY.relative_to(ROOT)),
        "--spec-md",
        str(SPEC_MD.relative_to(ROOT)),
    ]
    ret = _run_subprocess(cmd_bt, cwd=ROOT, env=env, log_path=log_dir / "run_backtest.log")
    if ret != 0:
        raise RuntimeError(f"run_backtest failed exit={ret}")


def _sample_smoke_dates(year: int, dates_per_year: int) -> list[pd.Timestamp]:
    adapter = MatrixAdapter(matrix_root=ROOT / ".data" / "matrix")
    close = adapter.get_matrix(FM.CLOSE, warn_stale=False)
    intraday = adapter.get_matrix(FM.INTRADAY_FIELDS[0], warn_stale=False)
    if not isinstance(close.index, pd.DatetimeIndex):
        close.index = pd.DatetimeIndex(pd.to_datetime(close.index), name="date")
    if not isinstance(intraday.index, pd.DatetimeIndex):
        intraday.index = pd.DatetimeIndex(pd.to_datetime(intraday.index), name="date")
    close = close.sort_index()
    intraday_max = pd.Timestamp(intraday.index.max())
    eligible: list[pd.Timestamp] = []
    for pos, dt in enumerate(close.index):
        if int(dt.year) != int(year):
            continue
        if pos < FM.WEEKLY_LOOKBACK_DAYS + 5:
            continue
        if pos + 21 >= len(close.index):
            continue
        if pd.Timestamp(close.index[pos + 21]) > pd.Timestamp(close.index.max()):
            continue
        if pd.Timestamp(dt) > intraday_max:
            continue
        eligible.append(pd.Timestamp(dt))
    if not eligible:
        return []
    n = max(1, int(dates_per_year))
    picks = np.linspace(0, len(eligible) - 1, min(n, len(eligible))).round().astype(int)
    return [eligible[int(i)] for i in picks]


def _load_calc_data_for_date(dt: pd.Timestamp) -> dict[str, pd.DataFrame]:
    adapter = MatrixAdapter(matrix_root=ROOT / ".data" / "matrix")
    close_full = adapter.get_matrix(FM.CLOSE, warn_stale=False)
    if not isinstance(close_full.index, pd.DatetimeIndex):
        close_full.index = pd.DatetimeIndex(pd.to_datetime(close_full.index), name="date")
    close_full = close_full.sort_index()
    pos = int(close_full.index.get_indexer([dt], method="pad")[0])
    start = close_full.index[max(0, pos - 240)]
    end = close_full.index[pos]
    fields = [
        FM.OPEN,
        FM.HIGH,
        FM.LOW,
        FM.CLOSE,
        FM.VOLUME,
        FM.VWAP,
        FM.TURNOVER,
        FM.AMOUNT,
        FM.MARKET_CAP,
        FM.ADJ,
        FM.UNIVERSE,
        FM.ST_FLAG,
        FM.SUSPENDED,
        FM.LISTED_DATE,
        *FM.INTRADAY_FIELDS,
    ]
    data: dict[str, pd.DataFrame] = {}
    symbols = list(close_full.columns)
    for field in fields:
        if field == FM.LISTED_DATE:
            frame = adapter.get_matrix(field, warn_stale=False)
        elif field in {FM.ST_FLAG, FM.SUSPENDED}:
            frame = adapter.get_matrix(field, start=str(start.date()), end=str(end.date()), warn_stale=False)
            frame = frame.reindex(index=pd.DatetimeIndex([end]), columns=symbols).fillna(0.0)
        else:
            frame = adapter.get_matrix(field, start=str(start.date()), end=str(end.date()), warn_stale=False)
        data[field] = frame
    return data


def _forward_return_for_date(dt: pd.Timestamp) -> pd.Series:
    adapter = MatrixAdapter(matrix_root=ROOT / ".data" / "matrix")
    close = adapter.get_matrix(FM.CLOSE, warn_stale=False)
    adj = adapter.get_matrix(FM.ADJ, warn_stale=False)
    if not isinstance(close.index, pd.DatetimeIndex):
        close.index = pd.DatetimeIndex(pd.to_datetime(close.index), name="date")
    if not isinstance(adj.index, pd.DatetimeIndex):
        adj.index = pd.DatetimeIndex(pd.to_datetime(adj.index), name="date")
    close = close.sort_index()
    adj = adj.reindex(index=close.index, columns=close.columns)
    pos = int(close.index.get_indexer([dt], method="pad")[0])
    if pos + 21 >= len(close.index):
        return pd.Series(dtype=np.float32)
    adj_close = close * adj
    return adj_close.iloc[pos + 21] / adj_close.iloc[pos + 1] - 1.0


def _top_bottom_spread(score: pd.Series, ret: pd.Series) -> float:
    pair = pd.concat([score.rename("score"), ret.rename("ret")], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    if len(pair) < 100:
        return float("nan")
    top = pair["score"].quantile(0.8)
    bottom = pair["score"].quantile(0.2)
    top_ret = pair.loc[pair["score"] >= top, "ret"].mean()
    bottom_ret = pair.loc[pair["score"] <= bottom, "ret"].mean()
    return float(top_ret - bottom_ret)


def _normalize_date_index(frame: pd.DataFrame) -> pd.DataFrame:
    if isinstance(frame.index, pd.MultiIndex):
        frame = frame.groupby(level=-1).last()
    if not isinstance(frame.index, pd.DatetimeIndex):
        frame.index = pd.DatetimeIndex(pd.to_datetime(frame.index), name="date")
    return frame.sort_index()


def _bm_row_for_date(bm: pd.DataFrame, dt: pd.Timestamp) -> pd.Series:
    if dt in bm.index:
        return bm.loc[dt]
    pos = bm.index.get_indexer([dt], method="pad")[0]
    if pos < 0:
        return pd.Series(dtype=np.float32)
    return bm.iloc[int(pos)]


def _top_long_return(score: pd.Series, ret: pd.Series, *, quantile: float = 0.8, cost: float = 0.003) -> dict:
    pair = pd.concat([score.rename("score"), ret.rename("ret")], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    if len(pair) < 100:
        return {"n": int(len(pair)), "gross": float("nan"), "net": float("nan")}
    threshold = pair["score"].quantile(float(quantile))
    top = pair.loc[pair["score"] >= threshold, "ret"]
    gross = float(top.mean())
    return {"n": int(len(top)), "gross": gross, "net": gross - float(cost)}


def _finite_mean(rows: list[dict], key: str) -> float:
    vals = [float(r[key]) for r in rows if np.isfinite(float(r.get(key, float("nan"))))]
    return float(np.mean(vals)) if vals else float("nan")


def _finite_group_mean(rows: list[dict], key: str) -> list[float]:
    values = [r.get(key, []) for r in rows if isinstance(r.get(key, []), list)]
    values = [row for row in values if row]
    if not values:
        return []
    width = max(len(row) for row in values)
    out: list[float] = []
    for i in range(width):
        vals = [float(row[i]) for row in values if i < len(row) and np.isfinite(float(row[i]))]
        out.append(float(np.mean(vals)) if vals else float("nan"))
    return out


def _group_returns(score: pd.Series, ret: pd.Series, *, n_groups: int = 5) -> list[float]:
    pair = pd.concat([score.rename("score"), ret.rename("ret")], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    if len(pair) < max(100, n_groups * 20):
        return [float("nan")] * int(n_groups)
    ranks = pair["score"].rank(method="first")
    labels = pd.qcut(ranks, q=int(n_groups), labels=False, duplicates="drop")
    out: list[float] = []
    for group_id in range(int(n_groups)):
        vals = pair.loc[labels == group_id, "ret"]
        out.append(float(vals.mean()) if len(vals) else float("nan"))
    return out


def _load_stage2_model_for_inference(
    round_name: str,
    model_year: int,
    device: torch.device,
) -> tuple[torch.nn.Module, dict, Path]:
    path = _round_dir(round_name) / "checkpoints" / "stage2" / str(model_year) / "factorvae.pt"
    if not path.exists():
        raise FileNotFoundError(f"缺少 Stage-2 checkpoint: {path}")
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload.get("config", {})
    model = FactorVAEAggregator(
        n_inputs=int(config.get("n_inputs", 3)),
        latent_dim=int(config.get("latent_dim", 4)),
        hidden_dim=int(config.get("hidden_dim", 32)),
    ).to(device)
    model.load_state_dict(payload["state_dict"], strict=True)
    model.eval()
    return model, payload, path


def _year_gate_decision(
    *,
    round_name: str,
    year: int,
    model_rankic_mean: float,
    bm_rankic_mean: float,
    pre2020_ratio: float,
    post2020_cum_ratio: float,
) -> dict:
    yearly_ratio = (
        float(model_rankic_mean / bm_rankic_mean)
        if np.isfinite(model_rankic_mean) and np.isfinite(bm_rankic_mean) and abs(bm_rankic_mean) > 1e-12
        else float("nan")
    )
    round_dir = _round_dir(round_name)
    prior_payloads: list[dict] = []
    for path in sorted((round_dir / "logs").glob("gate_year_*_v3.json")):
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if int(obj.get("year", -1)) < int(year):
            prior_payloads.append(obj)
    cumulative_years = [p for p in prior_payloads if 2020 <= int(p.get("year", -1)) <= int(year)]
    current_stub = {
        "year": int(year),
        "summary": {"model_rankic_mean": model_rankic_mean, "bm_rankic_mean": bm_rankic_mean},
    }
    if int(year) >= 2020:
        cumulative_years.append(current_stub)
    cum_model = (
        float(np.nansum([float(p["summary"].get("model_rankic_mean", np.nan)) for p in cumulative_years]))
        if cumulative_years else float("nan")
    )
    cum_bm = (
        float(np.nansum([float(p["summary"].get("bm_rankic_mean", np.nan)) for p in cumulative_years]))
        if cumulative_years else float("nan")
    )
    cumulative_ratio = (
        float(cum_model / cum_bm)
        if np.isfinite(cum_model) and np.isfinite(cum_bm) and abs(cum_bm) > 1e-12
        else float("nan")
    )
    if int(year) < 2020:
        passed = np.isfinite(yearly_ratio) and yearly_ratio >= float(pre2020_ratio)
        gate_metric = "yearly_rankic_ratio"
        required_ratio = float(pre2020_ratio)
        observed_ratio = yearly_ratio
    else:
        passed = np.isfinite(cumulative_ratio) and cumulative_ratio >= float(post2020_cum_ratio)
        gate_metric = "cumulative_post2020_rankic_ratio"
        required_ratio = float(post2020_cum_ratio)
        observed_ratio = cumulative_ratio
    return {
        "status": "pass" if passed else "fail",
        "yearly_rankic_ratio": yearly_ratio,
        "cumulative_post2020_years": [int(p.get("year")) for p in cumulative_years],
        "cumulative_post2020_model_rankic_sum": cum_model,
        "cumulative_post2020_bm_rankic_sum": cum_bm,
        "cumulative_post2020_rankic_ratio": cumulative_ratio,
        "gate_metric": gate_metric,
        "required_ratio": required_ratio,
        "observed_ratio": observed_ratio,
    }


def _eligible_eval_indices(label_pack: LabelPack, year: int, dates_limit: int = 0) -> list[int]:
    idxs = [
        idx
        for idx, dt in enumerate(label_pack.dates)
        if int(pd.Timestamp(dt).year) == int(year)
        and idx + 21 < len(label_pack.dates)
        and np.isfinite(label_pack.forward_returns[idx]).any()
    ]
    if dates_limit and dates_limit > 0 and len(idxs) > dates_limit:
        picks = np.linspace(0, len(idxs) - 1, int(dates_limit)).round().astype(int)
        idxs = [idxs[int(i)] for i in picks]
    return idxs


def _fast_full_year_eval_payload(args: argparse.Namespace) -> dict:
    start_ts = time.time()
    cfg = _load_config()
    _configure_torch_runtime(cfg)
    device = _device_from_arg(args.device)
    label_pack = build_label_pack()
    if getattr(args, "build_missing_serving_cache", False):
        cache_args = argparse.Namespace(
            round=args.round,
            years=str(args.year),
            datasets=",".join(FM.DATASETS),
            seeds=args.seeds,
            device=args.cache_device,
            overwrite=False,
        )
        cmd_cache_stage1_serving(cache_args)
    seeds = _seeds_from_arg(args.seeds, cfg)
    score_map, var_map = _load_serving_for_year(args.round, args.year, label_pack, seeds=seeds)
    stage2, stage2_payload, stage2_path = _load_stage2_model_for_inference(args.round, args.year, device)
    adapter = MatrixAdapter(matrix_root=ROOT / ".data" / "matrix")
    bm = _normalize_date_index(adapter.get_matrix(args.bm_field, warn_stale=False))
    rows: list[dict] = []
    model_nav = bm_nav = 1.0
    model_nav_gross = bm_nav_gross = 1.0
    with torch.no_grad():
        for idx in _eligible_eval_indices(label_pack, args.year, args.dates):
            dt = label_pack.dates[idx]
            item = _stage2_date_input(label_pack, idx, score_map, var_map)
            if item is None:
                continue
            scores_np, var_np, _y_np, ret_np, symbols = item
            scores = torch.from_numpy(scores_np.astype(np.float32)).to(device, non_blocking=True)
            variances = torch.from_numpy(var_np.astype(np.float32)).to(device, non_blocking=True)
            pred = stage2(scores, variances)
            model_raw = pd.Series(pred.detach().cpu().numpy(), index=symbols)
            model_score = model_raw.rank(pct=True)
            bm_score = _bm_row_for_date(bm, pd.Timestamp(dt)).reindex(symbols)
            fwd = pd.Series(ret_np, index=symbols)
            valid = (
                model_score.replace([np.inf, -np.inf], np.nan).notna()
                & bm_score.replace([np.inf, -np.inf], np.nan).notna()
                & fwd.replace([np.inf, -np.inf], np.nan).notna()
            )
            model_valid = model_score[valid]
            bm_valid = bm_score[valid]
            fwd_valid = fwd[valid]
            model_rankic = _rank_corr(model_valid.to_numpy(dtype=np.float32), fwd_valid.to_numpy(dtype=np.float32))
            bm_rankic = _rank_corr(bm_valid.to_numpy(dtype=np.float32), fwd_valid.to_numpy(dtype=np.float32))
            model_top_bottom = _top_bottom_spread(model_valid, fwd_valid)
            bm_top_bottom = _top_bottom_spread(bm_valid, fwd_valid)
            model_long = _top_long_return(model_valid, fwd_valid)
            bm_long = _top_long_return(bm_valid, fwd_valid)
            if np.isfinite(model_long["gross"]):
                model_nav_gross *= 1.0 + float(model_long["gross"])
                model_nav *= 1.0 + float(model_long["net"])
            if np.isfinite(bm_long["gross"]):
                bm_nav_gross *= 1.0 + float(bm_long["gross"])
                bm_nav *= 1.0 + float(bm_long["net"])
            rows.append({
                "date": str(pd.Timestamp(dt).date()),
                "fair_n": int(valid.sum()),
                "model_rankic": model_rankic,
                "bm_rankic": bm_rankic,
                "model_top_bottom": model_top_bottom,
                "bm_top_bottom": bm_top_bottom,
                "model_long_gross_ret": model_long["gross"],
                "model_long_net_ret": model_long["net"],
                "bm_long_gross_ret": bm_long["gross"],
                "bm_long_net_ret": bm_long["net"],
                "model_group_ret": _group_returns(model_valid, fwd_valid),
                "bm_group_ret": _group_returns(bm_valid, fwd_valid),
                "model_long_n": int(model_long["n"]),
                "bm_long_n": int(bm_long["n"]),
                "model_nav_gross": model_nav_gross,
                "model_nav_net": model_nav,
                "bm_nav_gross": bm_nav_gross,
                "bm_nav_net": bm_nav,
            })
    model_rankic_mean = _finite_mean(rows, "model_rankic")
    bm_rankic_mean = _finite_mean(rows, "bm_rankic")
    gate = _year_gate_decision(
        round_name=args.round,
        year=int(args.year),
        model_rankic_mean=model_rankic_mean,
        bm_rankic_mean=bm_rankic_mean,
        pre2020_ratio=float(args.pre2020_ratio),
        post2020_cum_ratio=float(args.post2020_cum_ratio),
    )
    summary = {
        "round": args.round,
        "year": int(args.year),
        "eval_scope": "full_year_cached_stage1_serving",
        "date_count": len(rows),
        "date_start": rows[0]["date"] if rows else None,
        "date_end": rows[-1]["date"] if rows else None,
        "fair_n_mean": _finite_mean(rows, "fair_n"),
        "model_rankic_mean": model_rankic_mean,
        "bm_rankic_mean": bm_rankic_mean,
        "rankic_ratio_to_bm": gate["yearly_rankic_ratio"],
        "model_top_bottom_mean": _finite_mean(rows, "model_top_bottom"),
        "bm_top_bottom_mean": _finite_mean(rows, "bm_top_bottom"),
        "model_group_ret_mean": _finite_group_mean(rows, "model_group_ret"),
        "bm_group_ret_mean": _finite_group_mean(rows, "bm_group_ret"),
        "model_long_gross_ret_mean": _finite_mean(rows, "model_long_gross_ret"),
        "model_long_net_ret_mean": _finite_mean(rows, "model_long_net_ret"),
        "bm_long_gross_ret_mean": _finite_mean(rows, "bm_long_gross_ret"),
        "bm_long_net_ret_mean": _finite_mean(rows, "bm_long_net_ret"),
        "model_long_nav_gross_end": model_nav_gross,
        "model_long_nav_net_end": model_nav,
        "bm_long_nav_gross_end": bm_nav_gross,
        "bm_long_nav_net_end": bm_nav,
        "cost_round_trip": 0.003,
        "long_quantile": 0.8,
        "stage2_checkpoint": str(stage2_path),
        "stage2_manifest": stage2_payload.get("manifest", {}),
        "elapsed_sec": float(time.time() - start_ts),
        **{k: v for k, v in gate.items() if k != "status"},
    }
    return {
        "schema_version": "xlstm_full_year_stage2_v3_eval.v2",
        "status": gate["status"],
        "created_at_utc": datetime.utcnow().isoformat(timespec="seconds"),
        "note": "fast eval uses cached stage1_serving parquet generated by same-year checkpoints; stage1_oos remains validation-only",
        "summary": summary,
        "rows": rows,
    }


def cmd_eval_full_year(args: argparse.Namespace) -> int:
    payload = _fast_full_year_eval_payload(args)
    out = _round_dir(args.round) / "logs" / f"full_year_{args.year}_stage2_v3_eval.json"
    _write_json(out, payload)
    gate_payload = {
        "schema_version": "xlstm_year_v3_gate.v2",
        "status": payload["status"],
        "round": args.round,
        "year": int(args.year),
        "bm": args.bm_field,
        "dates": payload["rows"],
        "summary": payload["summary"],
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    _write_json(_round_dir(args.round) / "logs" / f"gate_year_{args.year}_v3.json", gate_payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["status"] == "pass" or args.no_fail else 2


def _gate_payload_for_year(
    *,
    round_name: str,
    year: int,
    bm_field: str,
    dates: list[pd.Timestamp],
    pre2020_ratio: float,
    post2020_cum_ratio: float,
) -> dict:
    round_dir = _round_dir(round_name)
    os.environ["AQH_XLSTM_ROUND_DIR"] = str(round_dir)
    os.environ["AQH_XLSTM_CHECKPOINT_DIR"] = str(round_dir / "checkpoints")
    adapter = MatrixAdapter(matrix_root=ROOT / ".data" / "matrix")
    bm = _normalize_date_index(adapter.get_matrix(bm_field, warn_stale=False))
    factor = FM.Factor()
    rows: list[dict] = []
    model_nav = bm_nav = 1.0
    model_nav_gross = bm_nav_gross = 1.0
    for dt in dates:
        data = _load_calc_data_for_date(dt)
        model_score = factor.calc(data)
        bm_score = _bm_row_for_date(bm, dt).reindex(model_score.index)
        fwd = _forward_return_for_date(dt).reindex(model_score.index)
        valid = (
            model_score.replace([np.inf, -np.inf], np.nan).notna()
            & bm_score.replace([np.inf, -np.inf], np.nan).notna()
            & fwd.replace([np.inf, -np.inf], np.nan).notna()
        )
        model_valid = model_score[valid]
        bm_valid = bm_score[valid]
        fwd_valid = fwd[valid]
        model_rankic = _rank_corr(model_valid.to_numpy(dtype=np.float32), fwd_valid.to_numpy(dtype=np.float32))
        bm_rankic = _rank_corr(bm_valid.to_numpy(dtype=np.float32), fwd_valid.to_numpy(dtype=np.float32))
        model_top_bottom = _top_bottom_spread(model_valid, fwd_valid)
        bm_top_bottom = _top_bottom_spread(bm_valid, fwd_valid)
        model_long = _top_long_return(model_valid, fwd_valid)
        bm_long = _top_long_return(bm_valid, fwd_valid)
        if np.isfinite(model_long["gross"]):
            model_nav_gross *= 1.0 + float(model_long["gross"])
            model_nav *= 1.0 + float(model_long["net"])
        if np.isfinite(bm_long["gross"]):
            bm_nav_gross *= 1.0 + float(bm_long["gross"])
            bm_nav *= 1.0 + float(bm_long["net"])
        rows.append({
            "date": str(pd.Timestamp(dt).date()),
            "fair_n": int(valid.sum()),
            "model_rankic": model_rankic,
            "bm_rankic": bm_rankic,
            "model_top_bottom": model_top_bottom,
            "bm_top_bottom": bm_top_bottom,
            "model_long_gross_ret": model_long["gross"],
            "model_long_net_ret": model_long["net"],
            "bm_long_gross_ret": bm_long["gross"],
            "bm_long_net_ret": bm_long["net"],
            "model_long_n": int(model_long["n"]),
            "bm_long_n": int(bm_long["n"]),
            "model_nav_net": model_nav,
            "bm_nav_net": bm_nav,
            "model_nav_gross": model_nav_gross,
            "bm_nav_gross": bm_nav_gross,
        })
    model_rankic_mean = _finite_mean(rows, "model_rankic")
    bm_rankic_mean = _finite_mean(rows, "bm_rankic")
    yearly_ratio = float(model_rankic_mean / bm_rankic_mean) if np.isfinite(model_rankic_mean) and np.isfinite(bm_rankic_mean) and abs(bm_rankic_mean) > 1e-12 else float("nan")

    prior_payloads: list[dict] = []
    for path in sorted((round_dir / "logs").glob("gate_year_*_v3.json")):
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if int(obj.get("year", -1)) < int(year):
            prior_payloads.append(obj)
    cumulative_years = [p for p in prior_payloads if 2020 <= int(p.get("year", -1)) <= int(year)]
    current_stub = {
        "year": int(year),
        "summary": {"model_rankic_mean": model_rankic_mean, "bm_rankic_mean": bm_rankic_mean},
    }
    if int(year) >= 2020:
        cumulative_years.append(current_stub)
    cum_model = float(np.nansum([float(p["summary"].get("model_rankic_mean", np.nan)) for p in cumulative_years])) if cumulative_years else float("nan")
    cum_bm = float(np.nansum([float(p["summary"].get("bm_rankic_mean", np.nan)) for p in cumulative_years])) if cumulative_years else float("nan")
    cumulative_ratio = float(cum_model / cum_bm) if np.isfinite(cum_model) and np.isfinite(cum_bm) and abs(cum_bm) > 1e-12 else float("nan")
    if int(year) < 2020:
        passed = np.isfinite(yearly_ratio) and yearly_ratio >= float(pre2020_ratio)
        gate_metric = "yearly_rankic_ratio"
        required_ratio = float(pre2020_ratio)
        observed_ratio = yearly_ratio
    else:
        passed = np.isfinite(cumulative_ratio) and cumulative_ratio >= float(post2020_cum_ratio)
        gate_metric = "cumulative_post2020_rankic_ratio"
        required_ratio = float(post2020_cum_ratio)
        observed_ratio = cumulative_ratio

    return {
        "schema_version": "xlstm_year_v3_gate.v1",
        "status": "pass" if passed else "fail",
        "round": round_name,
        "year": int(year),
        "bm": bm_field,
        "dates": rows,
        "summary": {
            "n_dates": len(rows),
            "fair_n_mean": _finite_mean(rows, "fair_n"),
            "model_rankic_mean": model_rankic_mean,
            "bm_rankic_mean": bm_rankic_mean,
            "yearly_rankic_ratio": yearly_ratio,
            "model_top_bottom_mean": _finite_mean(rows, "model_top_bottom"),
            "bm_top_bottom_mean": _finite_mean(rows, "bm_top_bottom"),
            "model_long_net_ret_mean": _finite_mean(rows, "model_long_net_ret"),
            "bm_long_net_ret_mean": _finite_mean(rows, "bm_long_net_ret"),
            "model_long_nav_net_end": model_nav,
            "bm_long_nav_net_end": bm_nav,
            "model_long_nav_gross_end": model_nav_gross,
            "bm_long_nav_gross_end": bm_nav_gross,
            "cumulative_post2020_years": [int(p.get("year")) for p in cumulative_years],
            "cumulative_post2020_model_rankic_sum": cum_model,
            "cumulative_post2020_bm_rankic_sum": cum_bm,
            "cumulative_post2020_rankic_ratio": cumulative_ratio,
            "gate_metric": gate_metric,
            "required_ratio": required_ratio,
            "observed_ratio": observed_ratio,
            "cost_round_trip": 0.003,
            "long_quantile": 0.8,
        },
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }


def cmd_gate_year(args: argparse.Namespace) -> int:
    smoke_path = _round_dir(args.round) / "logs" / f"smoke_year_{args.year}.json"
    if smoke_path.exists():
        smoke = json.loads(smoke_path.read_text(encoding="utf-8"))
        dates = [pd.Timestamp(row["date"]) for row in smoke.get("dates", [])]
    else:
        dates = _sample_smoke_dates(args.year, args.dates)
    if not dates:
        raise RuntimeError(f"year={args.year} v3 gate 没有可用日期")
    payload = _gate_payload_for_year(
        round_name=args.round,
        year=int(args.year),
        bm_field=args.bm_field,
        dates=dates,
        pre2020_ratio=float(args.pre2020_ratio),
        post2020_cum_ratio=float(args.post2020_cum_ratio),
    )
    out = _round_dir(args.round) / "logs" / f"gate_year_{args.year}_v3.json"
    _write_json(out, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["status"] == "pass" or args.no_fail else 2


def cmd_check_year(args: argparse.Namespace) -> int:
    statuses: dict[str, str] = {}
    if not args.skip_smoke:
        smoke_args = argparse.Namespace(
            round=args.round,
            year=args.year,
            dates=args.dates,
            min_coverage=args.min_coverage,
            min_mean_rankic=args.min_mean_rankic,
            no_fail=True,
        )
        cmd_smoke_year(smoke_args)
        smoke_path = _round_dir(args.round) / "logs" / f"smoke_year_{args.year}.json"
        statuses["smoke"] = json.loads(smoke_path.read_text(encoding="utf-8")).get("status", "missing")
    if not args.skip_v3_gate:
        gate_args = argparse.Namespace(
            round=args.round,
            year=args.year,
            dates=args.dates,
            bm_field=args.bm_field,
            pre2020_ratio=args.pre2020_ratio,
            post2020_cum_ratio=args.post2020_cum_ratio,
            no_fail=True,
        )
        cmd_gate_year(gate_args)
        gate_path = _round_dir(args.round) / "logs" / f"gate_year_{args.year}_v3.json"
        statuses["v3_gate"] = json.loads(gate_path.read_text(encoding="utf-8")).get("status", "missing")
    passed = bool(statuses) and all(value == "pass" for value in statuses.values())
    payload = {
        "schema_version": "xlstm_year_check.v1",
        "status": "pass" if passed else "fail",
        "round": args.round,
        "year": int(args.year),
        "checks": statuses,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    out = _round_dir(args.round) / "logs" / f"check_year_{args.year}.json"
    _write_json(out, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if passed or args.no_fail else 2


def _launch_annual_check(args: argparse.Namespace, year: int) -> dict:
    log_dir = _round_dir(args.round) / "logs"
    log_path = log_dir / f"annual_check_{year}.log"
    cmd = [
        sys.executable,
        str(Path(__file__).relative_to(ROOT)),
        "check-year",
        "--round",
        args.round,
        "--year",
        str(year),
        "--dates",
        str(args.smoke_dates),
        "--min-coverage",
        str(args.smoke_min_coverage),
        "--min-mean-rankic",
        str(args.smoke_min_mean_rankic),
        "--bm-field",
        args.v3_gate_bm_field,
        "--pre2020-ratio",
        str(args.v3_gate_pre2020_ratio),
        "--post2020-cum-ratio",
        str(args.v3_gate_post2020_cum_ratio),
    ]
    if not args.remote_annual_smoke:
        cmd.append("--skip-smoke")
    if not args.annual_v3_gate:
        cmd.append("--skip-v3-gate")
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    f = log_path.open("a", encoding="utf-8")
    f.write(f"$ {' '.join(cmd)}\n")
    f.flush()
    proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdout=f, stderr=subprocess.STDOUT, text=True)
    proc._aqh_log_file = f  # type: ignore[attr-defined]
    _log(args.round, f"annual check launched year={year} pid={proc.pid} log={log_path}")
    return {"proc": proc, "year": int(year), "log_path": str(log_path)}


def cmd_smoke_year(args: argparse.Namespace) -> int:
    round_dir = _round_dir(args.round)
    os.environ["AQH_XLSTM_ROUND_DIR"] = str(round_dir)
    os.environ["AQH_XLSTM_CHECKPOINT_DIR"] = str(round_dir / "checkpoints")
    dates = _sample_smoke_dates(args.year, args.dates)
    rows = []
    factor = FM.Factor()
    for dt in dates:
        data = _load_calc_data_for_date(dt)
        score = factor.calc(data)
        fwd = _forward_return_for_date(dt).reindex(score.index)
        valid = score.replace([np.inf, -np.inf], np.nan).notna() & fwd.replace([np.inf, -np.inf], np.nan).notna()
        score_valid = score[valid]
        fwd_valid = fwd[valid]
        rankic = _rank_corr(score_valid.to_numpy(dtype=np.float32), fwd_valid.to_numpy(dtype=np.float32))
        spread = _top_bottom_spread(score_valid, fwd_valid)
        rows.append({
            "date": str(pd.Timestamp(dt).date()),
            "n_score": int(score.notna().sum()),
            "n_valid": int(valid.sum()),
            "coverage": float(valid.sum() / max(score.notna().sum(), 1)),
            "score_std": float(score_valid.std(skipna=True)) if len(score_valid) else float("nan"),
            "rankic_fwd20": rankic,
            "top_bottom_fwd20": spread,
        })
    finite_rankic = [r["rankic_fwd20"] for r in rows if np.isfinite(r["rankic_fwd20"])]
    finite_spread = [r["top_bottom_fwd20"] for r in rows if np.isfinite(r["top_bottom_fwd20"])]
    min_coverage = min([r["coverage"] for r in rows], default=0.0)
    min_score_std = min([r["score_std"] for r in rows if np.isfinite(r["score_std"])], default=0.0)
    mean_rankic = float(np.mean(finite_rankic)) if finite_rankic else float("nan")
    mean_spread = float(np.mean(finite_spread)) if finite_spread else float("nan")
    hard_ok = bool(rows) and min_coverage >= float(args.min_coverage) and min_score_std > 1e-6 and np.isfinite(mean_rankic)
    has_prediction_power = hard_ok and mean_rankic > float(args.min_mean_rankic)
    status = "pass" if has_prediction_power else ("suspect" if hard_ok else "fail")
    payload = {
        "schema_version": "xlstm_year_smoke.v1",
        "status": status,
        "round": args.round,
        "year": int(args.year),
        "dates": rows,
        "summary": {
            "n_dates": len(rows),
            "min_coverage": min_coverage,
            "min_score_std": min_score_std,
            "mean_rankic_fwd20": mean_rankic,
            "mean_top_bottom_fwd20": mean_spread,
            "min_mean_rankic": float(args.min_mean_rankic),
            "min_coverage_required": float(args.min_coverage),
            "has_prediction_power": has_prediction_power,
        },
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    out = round_dir / "logs" / f"smoke_year_{args.year}.json"
    _write_json(out, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if status == "pass" or args.no_fail else 2


def cmd_full(args: argparse.Namespace) -> int:
    _guard_training_allowed()
    cfg = _load_config()
    plan = build_task_plan(args.round)
    _write_json(_round_dir(args.round) / "logs" / "featurize_task_plan.json", plan)
    if args.concurrency:
        concurrency = int(args.concurrency)
        reason = "cli override"
    else:
        concurrency, reason = _choose_concurrency(cfg)
    years = _years_from_args(args)
    annual_gate = bool(args.annual_local_gate)
    annual_checks: list[dict] = []
    _log(
        args.round,
        f"full start years={years} concurrency={concurrency} reason={reason} "
        f"annual_gate={annual_gate} remote_smoke={args.remote_annual_smoke} "
        f"annual_v3_gate={args.annual_v3_gate} parallel_annual_check={args.parallel_annual_check}",
    )
    for year in years:
        _poll_annual_checks(args.round, annual_checks, fail_fast=True)
        year_args = argparse.Namespace(
            round=args.round,
            years=str(year),
            concurrency=args.concurrency,
            max_epochs=args.max_epochs,
            max_dates=args.max_dates,
            max_symbols=args.max_symbols,
            skip_score_backtest=True,
            annual_local_gate=args.annual_local_gate,
        )
        _log(args.round, f"year={year} stage1 group start")
        selected_tasks, remaining_tasks, sample_gate = _sample_in_quick_gate_split(args.round, year, plan, cfg)
        if sample_gate.get("enabled"):
            _write_json(
                _round_dir(args.round) / "logs" / f"sample_in_quick_gate_plan_{year}.json",
                {
                    "schema_version": "xlstm_sample_in_quick_gate_plan.v1",
                    "round": args.round,
                    "year": int(year),
                    "sample_gate": sample_gate,
                    "selected_tasks": [
                        {"task_id": task["task_id"], "dataset": task["dataset"], "seed": int(task["seed"])}
                        for task in selected_tasks
                    ],
                    "remaining_tasks": [
                        {"task_id": task["task_id"], "dataset": task["dataset"], "seed": int(task["seed"])}
                        for task in remaining_tasks
                    ],
                    "created_at": datetime.now().isoformat(timespec="seconds"),
                },
            )
            _log(
                args.round,
                f"year={year} sample-in quick gate start "
                f"selected={sample_gate['selected_keys']} threshold>={sample_gate['min_mean_best_val_rankic']:.4f}",
            )
            _run_stage1_group(year_args, cfg, concurrency, annual_checks=annual_checks, tasks=selected_tasks)
            sample_payload = _evaluate_sample_in_quick_gate(args.round, year, selected_tasks, cfg)
            _log(
                args.round,
                f"year={year} sample-in quick gate {sample_payload['status']} "
                f"mean_best_val_rankic={sample_payload['mean_best_val_rankic']:.5f} "
                f"threshold={sample_payload['threshold']:.5f}",
            )
            if sample_payload["status"] != "pass":
                raise RuntimeError(
                    f"year={year} sample-in quick gate failed: "
                    f"mean_best_val_rankic={sample_payload['mean_best_val_rankic']:.5f} "
                    f"threshold={sample_payload['threshold']:.5f}"
                )
            if remaining_tasks:
                _log(args.round, f"year={year} sample-in quick gate passed; remaining stage1 tasks start")
                _run_stage1_group(year_args, cfg, concurrency, annual_checks=annual_checks, tasks=remaining_tasks)
        else:
            _run_stage1_group(year_args, cfg, concurrency, annual_checks=annual_checks)
        _poll_annual_checks(args.round, annual_checks, fail_fast=True)
        _log(args.round, f"year={year} stage2 start")
        stage2_args = argparse.Namespace(
            round=args.round,
            years=str(year),
            max_epochs=args.max_epochs,
            max_dates=args.max_dates,
            max_symbols=args.max_symbols,
        )
        cmd_train_stage2(stage2_args)
        _poll_annual_checks(args.round, annual_checks, fail_fast=True)
        if args.stage1_serving_cache:
            cache_args = argparse.Namespace(
                round=args.round,
                years=str(year),
                datasets="daily,weekly,intraday",
                seeds="",
                device=args.serving_cache_device,
                overwrite=False,
            )
            _log(args.round, f"year={year} stage1 serving cache start device={args.serving_cache_device}")
            cmd_cache_stage1_serving(cache_args)
            _log(args.round, f"year={year} stage1 serving cache done")
            _poll_annual_checks(args.round, annual_checks, fail_fast=True)
        marker = _write_year_ready(args.round, year, {
            "stage1_tasks": len(plan["tasks"]),
            "stage2_checkpoint": str(_round_dir(args.round) / "checkpoints" / "stage2" / str(year) / "factorvae.pt"),
        })
        _log(args.round, f"year={year} ready marker={marker}")
        if args.remote_annual_smoke or args.annual_v3_gate:
            if args.parallel_annual_check:
                annual_checks.append(_launch_annual_check(args, year))
            else:
                check_args = argparse.Namespace(
                    round=args.round,
                    year=year,
                    dates=args.smoke_dates,
                    min_coverage=args.smoke_min_coverage,
                    min_mean_rankic=args.smoke_min_mean_rankic,
                    bm_field=args.v3_gate_bm_field,
                    pre2020_ratio=args.v3_gate_pre2020_ratio,
                    post2020_cum_ratio=args.v3_gate_post2020_cum_ratio,
                    skip_smoke=not args.remote_annual_smoke,
                    skip_v3_gate=not args.annual_v3_gate,
                    no_fail=False,
                )
                _log(args.round, f"year={year} annual check start")
                ret = cmd_check_year(check_args)
                if ret != 0:
                    raise RuntimeError(f"year={year} annual check failed")
                _log(args.round, f"year={year} annual check pass")
        if annual_gate:
            _wait_for_year_approval(args.round, year)
    _wait_annual_checks(args.round, annual_checks)
    if not args.skip_score_backtest:
        _run_score_and_backtest(args)
    status = {
        "status": "done",
        "phase": "full",
        "round": args.round,
        "concurrency": concurrency,
        "skip_score_backtest": bool(args.skip_score_backtest),
        "remote_annual_smoke": bool(args.remote_annual_smoke),
        "annual_local_gate": bool(args.annual_local_gate),
        "annual_v3_gate": bool(args.annual_v3_gate),
        "parallel_annual_check": bool(args.parallel_annual_check),
        "stage1_serving_cache": bool(args.stage1_serving_cache),
        "serving_cache_device": args.serving_cache_device,
        "v3_gate_bm_field": args.v3_gate_bm_field,
        "v3_gate_pre2020_ratio": float(args.v3_gate_pre2020_ratio),
        "v3_gate_post2020_cum_ratio": float(args.v3_gate_post2020_cum_ratio),
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }
    _write_json(_round_dir(args.round) / "logs" / "train_status.json", status)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="xLSTM-FactorVAE training entrypoint")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_plan = sub.add_parser("plan", help="write Featurize stage task plan")
    p_plan.add_argument("--round", default="r1")
    p_plan.set_defaults(func=cmd_plan)

    p_cache = sub.add_parser("prepare-cache", help="prebuild per-dataset feature-pack cache")
    p_cache.add_argument("--round", default="r1")
    p_cache.add_argument("--datasets", default="daily,weekly,intraday")
    p_cache.set_defaults(func=cmd_prepare_cache)

    p_s1 = sub.add_parser("train-stage1", help="run one dataset/seed stage-1 task on Featurize")
    p_s1.add_argument("--round", default="r1")
    p_s1.add_argument("--dataset", choices=["daily", "weekly", "intraday"], required=True)
    p_s1.add_argument("--seed", type=int, required=True)
    p_s1.add_argument("--years", default="")
    p_s1.add_argument("--max-epochs", type=int, default=0)
    p_s1.add_argument("--max-dates", type=int, default=0)
    p_s1.add_argument("--max-symbols", type=int, default=0)
    p_s1.set_defaults(func=cmd_train_stage1)

    p_s2 = sub.add_parser("train-stage2", help="run FactorVAE aggregation after stage-1")
    p_s2.add_argument("--round", default="r1")
    p_s2.add_argument("--years", default="")
    p_s2.add_argument("--max-epochs", type=int, default=0)
    p_s2.add_argument("--max-dates", type=int, default=0)
    p_s2.add_argument("--max-symbols", type=int, default=0)
    p_s2.set_defaults(func=cmd_train_stage2)

    p_serving = sub.add_parser("cache-stage1-serving", help="cache serving-year Stage-1 scores for fast full-year eval")
    p_serving.add_argument("--round", default="r1")
    p_serving.add_argument("--years", default="")
    p_serving.add_argument("--datasets", default="daily,weekly,intraday")
    p_serving.add_argument("--seeds", default="")
    p_serving.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    p_serving.add_argument("--overwrite", action="store_true")
    p_serving.set_defaults(func=cmd_cache_stage1_serving)

    p_a9 = sub.add_parser("export-stage1-a9", help="export Stage-1 formal scores and weak embeddings for A9 Stage-2 research")
    p_a9.add_argument("--round", default="r1")
    p_a9.add_argument("--years", default="")
    p_a9.add_argument("--datasets", default="daily,weekly,intraday")
    p_a9.add_argument("--seeds", default="")
    p_a9.add_argument("--scope", default="oos,serving", help="comma-separated: oos, serving, or all")
    p_a9.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    p_a9.add_argument("--overwrite", action="store_true")
    p_a9.add_argument("--no-weak", action="store_true")
    p_a9.add_argument("--strict", action="store_true", help="fail on missing checkpoint instead of skipping")
    p_a9.set_defaults(func=cmd_export_stage1_a9)

    p_full_eval = sub.add_parser("eval-full-year", help="full-year Stage-2/v3 eval using cached stage1_serving parquet")
    p_full_eval.add_argument("--round", default="r1")
    p_full_eval.add_argument("--year", type=int, required=True)
    p_full_eval.add_argument("--dates", type=int, default=0, help="0 means all eligible trading dates")
    p_full_eval.add_argument("--seeds", default="")
    p_full_eval.add_argument("--bm-field", default="remote_hy_scores_v3")
    p_full_eval.add_argument("--pre2020-ratio", type=float, default=0.70)
    p_full_eval.add_argument("--post2020-cum-ratio", type=float, default=0.90)
    p_full_eval.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    p_full_eval.add_argument("--cache-device", default="auto", choices=["auto", "cpu", "cuda"])
    p_full_eval.add_argument("--build-missing-serving-cache", action="store_true")
    p_full_eval.add_argument("--no-fail", action="store_true")
    p_full_eval.set_defaults(func=cmd_eval_full_year)

    p_smoke = sub.add_parser("smoke-year", help="run local annual inference smoke and fwd20 predictive check")
    p_smoke.add_argument("--round", default="r1")
    p_smoke.add_argument("--year", type=int, required=True)
    p_smoke.add_argument("--dates", type=int, default=5)
    p_smoke.add_argument("--min-coverage", type=float, default=0.2)
    p_smoke.add_argument("--min-mean-rankic", type=float, default=0.0)
    p_smoke.add_argument("--no-fail", action="store_true")
    p_smoke.set_defaults(func=cmd_smoke_year)

    p_gate = sub.add_parser("gate-year", help="compare annual smoke inference with remote_hy_scores_v3")
    p_gate.add_argument("--round", default="r1")
    p_gate.add_argument("--year", type=int, required=True)
    p_gate.add_argument("--dates", type=int, default=5)
    p_gate.add_argument("--bm-field", default="remote_hy_scores_v3")
    p_gate.add_argument("--pre2020-ratio", type=float, default=0.70)
    p_gate.add_argument("--post2020-cum-ratio", type=float, default=0.90)
    p_gate.add_argument("--no-fail", action="store_true")
    p_gate.set_defaults(func=cmd_gate_year)

    p_check = sub.add_parser("check-year", help="run annual smoke plus v3 gate")
    p_check.add_argument("--round", default="r1")
    p_check.add_argument("--year", type=int, required=True)
    p_check.add_argument("--dates", type=int, default=5)
    p_check.add_argument("--min-coverage", type=float, default=0.2)
    p_check.add_argument("--min-mean-rankic", type=float, default=0.0)
    p_check.add_argument("--bm-field", default="remote_hy_scores_v3")
    p_check.add_argument("--pre2020-ratio", type=float, default=0.70)
    p_check.add_argument("--post2020-cum-ratio", type=float, default=0.90)
    p_check.add_argument("--skip-smoke", action="store_true")
    p_check.add_argument("--skip-v3-gate", action="store_true")
    p_check.add_argument("--no-fail", action="store_true")
    p_check.set_defaults(func=cmd_check_year)

    p_full = sub.add_parser("full", help="run full cloud training, inference, and backtest")
    p_full.add_argument("--round", default="r1")
    p_full.add_argument("--years", default="")
    p_full.add_argument("--concurrency", type=int, default=0)
    p_full.add_argument("--max-epochs", type=int, default=0)
    p_full.add_argument("--max-dates", type=int, default=0)
    p_full.add_argument("--max-symbols", type=int, default=0)
    p_full.add_argument("--skip-score-backtest", action="store_true")
    p_full.add_argument("--remote-annual-smoke", dest="remote_annual_smoke", action="store_true")
    p_full.add_argument("--no-remote-annual-smoke", dest="remote_annual_smoke", action="store_false")
    p_full.add_argument("--annual-local-gate", dest="annual_local_gate", action="store_true")
    p_full.add_argument("--no-annual-local-gate", dest="annual_local_gate", action="store_false")
    p_full.add_argument("--smoke-dates", type=int, default=5)
    p_full.add_argument("--smoke-min-coverage", type=float, default=0.2)
    p_full.add_argument("--smoke-min-mean-rankic", type=float, default=0.0)
    p_full.add_argument("--annual-v3-gate", dest="annual_v3_gate", action="store_true")
    p_full.add_argument("--no-annual-v3-gate", dest="annual_v3_gate", action="store_false")
    p_full.add_argument("--v3-gate-bm-field", default="remote_hy_scores_v3")
    p_full.add_argument("--v3-gate-pre2020-ratio", type=float, default=0.70)
    p_full.add_argument("--v3-gate-post2020-cum-ratio", type=float, default=0.90)
    p_full.add_argument("--parallel-annual-check", dest="parallel_annual_check", action="store_true")
    p_full.add_argument("--sync-annual-check", dest="parallel_annual_check", action="store_false")
    p_full.add_argument("--stage1-serving-cache", dest="stage1_serving_cache", action="store_true")
    p_full.add_argument("--no-stage1-serving-cache", dest="stage1_serving_cache", action="store_false")
    p_full.add_argument("--serving-cache-device", default="auto", choices=["auto", "cpu", "cuda"])
    p_full.set_defaults(
        remote_annual_smoke=True,
        annual_local_gate=False,
        annual_v3_gate=True,
        parallel_annual_check=True,
        stage1_serving_cache=True,
    )
    p_full.set_defaults(func=cmd_full)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
