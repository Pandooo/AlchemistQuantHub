"""Factor: US_ABCM_RGRU_COMBINED
SPEC: factor/panyue/us_abcm_research/SPEC.md (v0.3.14-r3-ex-atri)

Artifact commands:
  --artifact train:YEAR      — 训练指定年份的 5 seed checkpoint (经 train_r1.py dag)
  --artifact infer:YEAR      — serving 推理导出 (经 train_r1.py infer)
  --artifact formal          — 5 seed raw alpha_pred 等权 formal factor 合成
  以上均 skip_score=True (训练/推理阶段不跑 calc)
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from quant_core.factor import (
    MAD_WINSORIZE_3SIGMA,
    STANDARDIZE_RANK,
    BaseFactor,
    Dependency,
    FactorArtifactResponse,
)

if "factor_r1" not in sys.modules:
    module_dir = str(Path(__file__).resolve().parent)
    if module_dir not in sys.path:
        sys.path.insert(0, module_dir)
import factor_r1 as FM  # noqa: E402, I001, N812

RESEARCH_DIR = Path(__file__).resolve().parents[1]
PATH_NAME = "weekly"
VARIANT = FM.PATH_VARIANTS[PATH_NAME]
LOOKBACK, SEQUENCE_STEPS, GROUP_SIZE = FM.feature_geometry(PATH_NAME)
PACK_SCHEMA_VERSION = 5
CHECKPOINT_SCHEMA_VERSION = 5
FIRST_MODEL_YEAR = 2019
PUBLISH_START = pd.Timestamp("2020-01-01")
PUBLISH_END = pd.Timestamp("2026-08-25")
ELIGIBILITY_POLICY = (
    "train=finite(y_neu_knn240)&feat_day_available; "
    "serving=feat_day_available only"
)
ROUND_DIR = Path(os.environ.get("AQH_FACTOR_ROUND_DIR") or (RESEARCH_DIR / "rounds" / "r3"))
CKPT_ROOT = ROUND_DIR / "checkpoints" / "stage1" / VARIANT
PACK_PATH = ROUND_DIR / "cache" / f"pack_{VARIANT}.pt"
SCALER_RELATIVE_PATH = (
    Path("factor") / "panyue" / "us_abcm_research" / "rounds" / "r3" /
    "cache" / f"pack_{VARIANT}.pt"
).as_posix()

_pack_cache: dict | None = None


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _current_code_sha256() -> dict[str, str]:
    """与 train_r1.py 的 code identity 保持同一事实源集合。"""
    paths = (
        Path(__file__).with_name("train_r1.py").resolve(),
        Path(FM.__file__).resolve(),
        Path(__file__).resolve(),
    )
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"代码指纹文件缺失: {missing}")
    return {path.name: _sha256_file(path) for path in paths}


def _digest_array(digest: hashlib._Hash, key: str, value: np.ndarray) -> None:
    """与 train_r1._digest_array 完全一致的 canonical array 摘要。"""
    arr = np.asarray(value)
    digest.update(key.encode("utf-8"))
    digest.update(str(arr.dtype).encode("ascii"))
    digest.update(json.dumps(list(arr.shape)).encode("ascii"))
    if arr.dtype.kind in "OUS":
        for item in arr.reshape(-1):
            raw = str(item).encode("utf-8")
            digest.update(len(raw).to_bytes(8, "little"))
            digest.update(raw)
        return
    contiguous = np.ascontiguousarray(arr)
    raw = memoryview(contiguous.view(np.uint8).reshape(-1))
    step = 64 * 1024 * 1024
    for offset in range(0, len(raw), step):
        digest.update(raw[offset:offset + step])


def _pack_content_sha256(payload: dict) -> str:
    """按训练侧 canonical keys 重算 pack 事实内容摘要。"""
    digest = hashlib.sha256()
    digest.update(str(payload["schema_version"]).encode("ascii"))
    digest.update(payload["path"].encode("utf-8"))
    digest.update(payload["variant"].encode("utf-8"))
    digest.update(json.dumps({
        "lookback": int(payload["lookback"]),
        "sequence_steps": int(payload["sequence_steps"]),
        "group_size": int(payload["group_size"]),
    }, sort_keys=True).encode("utf-8"))
    digest.update(json.dumps(payload["code_sha256"], sort_keys=True).encode("utf-8"))
    digest.update(json.dumps(
        payload["feature_contract"], sort_keys=True, separators=(",", ":")
    ).encode("utf-8"))
    for key in (
        "feature_names", "price_field_indices", "research_excluded_symbols", "dates", "symbols",
        "fields", "close_adj", "y_mse", "y_rsq", "y_eval",
        "base_train_mask", "feature_eligibility", "scaler",
    ):
        _digest_array(digest, key, payload[key])
    return digest.hexdigest()


def _require_sha256(value, *, field: str) -> str:
    if not isinstance(value, str) or len(value) != 64:
        raise ValueError(f"{field} 不是 64 位 SHA256: {value!r}")
    try:
        int(value, 16)
    except ValueError as exc:
        raise ValueError(f"{field} 不是十六进制 SHA256: {value!r}") from exc
    return value


def _symbols_as_text(values) -> np.ndarray:
    def _text(value) -> str:
        if isinstance(value, (bytes, np.bytes_)):
            return bytes(value).decode("utf-8")
        return str(value)

    return np.asarray([_text(value) for value in np.asarray(values).tolist()], dtype=object)


def _load_pack() -> dict:
    """严格加载 fresh r3 weekly pack，并缓存 serving 所需的无标签事实。"""
    global _pack_cache
    if _pack_cache is not None:
        return _pack_cache
    if not PACK_PATH.exists():
        raise FileNotFoundError(f"pack 不存在: {PACK_PATH}")

    pack = torch.load(PACK_PATH, map_location="cpu", weights_only=False)
    if not isinstance(pack, dict):
        raise ValueError(f"pack 根对象不是 dict: {PACK_PATH}")
    required = {
        "schema_version", "path", "variant", "feature_contract",
        "lookback", "sequence_steps", "group_size",
        "feature_names", "price_field_indices", "research_excluded_symbols", "dates", "symbols", "fields",
        "close_adj", "y_mse", "y_rsq", "y_eval", "base_train_mask",
        "feature_eligibility", "scaler", "code_sha256", "pack_sha256",
    }
    missing = required - set(pack)
    if missing:
        raise ValueError(f"pack 缺字段 {sorted(missing)}: {PACK_PATH}")
    identity = (
        pack["schema_version"],
        pack["path"],
        pack["variant"],
        pack["lookback"],
        pack["sequence_steps"],
        pack["group_size"],
    )
    expected_identity = (
        PACK_SCHEMA_VERSION, PATH_NAME, VARIANT,
        LOOKBACK, SEQUENCE_STEPS, GROUP_SIZE,
    )
    if identity != expected_identity:
        raise ValueError(
            f"pack 身份不匹配: {identity!r} != {expected_identity!r}"
        )

    current_code = _current_code_sha256()
    if pack["code_sha256"] != current_code:
        raise ValueError(
            f"pack code_sha256 漂移: pack={pack['code_sha256']} current={current_code}"
        )
    _require_sha256(pack["pack_sha256"], field="pack_sha256")
    actual_pack_sha256 = _pack_content_sha256(pack)
    if actual_pack_sha256 != pack["pack_sha256"]:
        raise ValueError(
            "pack canonical 内容摘要不匹配: "
            f"actual={actual_pack_sha256} expected={pack['pack_sha256']}"
        )
    FM.validate_feature_panel_contract(pack["fields"])

    if pack["feature_contract"] != FM.FEATURE_CONTRACT:
        raise ValueError("pack feature_contract mismatch")
    if tuple(np.asarray(pack["feature_names"]).astype(str)) != FM.FIELDS:
        raise ValueError("pack feature_names/order mismatch")
    if tuple(np.asarray(pack["price_field_indices"]).astype(int)) != (
        FM.PRICE_FIELD_INDICES
    ):
        raise ValueError("pack price_field_indices mismatch")
    if tuple(np.asarray(pack["research_excluded_symbols"]).astype(str)) != (
        FM.RESEARCH_EXCLUDED_SYMBOLS
    ):
        raise ValueError("pack research_excluded_symbols mismatch")
    raw_dates = np.asarray(pack["dates"])
    raw_symbols = np.asarray(pack["symbols"])
    if raw_dates.ndim != 1 or raw_symbols.ndim != 1:
        raise ValueError(
            f"pack axes 必须是一维: dates={raw_dates.shape} symbols={raw_symbols.shape}"
        )
    dates_day = raw_dates.astype("datetime64[D]")
    symbols = _symbols_as_text(raw_symbols)
    FM.validate_research_symbol_axis(symbols)
    eligibility = np.asarray(pack["feature_eligibility"], dtype=bool)
    scaler = np.asarray(pack["scaler"], dtype=np.float32)
    if not len(dates_day) or not len(symbols):
        raise ValueError("pack dates/symbols 不得为空")
    if np.isnat(dates_day).any() or (
            len(dates_day) > 1 and np.any(dates_day[1:] <= dates_day[:-1])):
        raise ValueError("pack dates 含 NaT、重复或非严格递增")
    if len(set(symbols.tolist())) != len(symbols):
        raise ValueError("pack symbols 含重复值")
    if eligibility.shape != (len(dates_day), len(symbols)):
        raise ValueError(
            "feature_eligibility 轴不匹配: "
            f"{eligibility.shape} != {(len(dates_day), len(symbols))}"
        )
    panel_shape = (len(dates_day), len(symbols))
    for key in (
        "close_adj", "y_mse", "y_rsq", "y_eval", "base_train_mask",
        "feature_eligibility",
    ):
        if np.asarray(pack[key]).shape != panel_shape:
            raise ValueError(
                f"pack {key} shape={np.asarray(pack[key]).shape} != {panel_shape}"
            )
    expected_fields = panel_shape + (len(FM.FIELDS),)
    if np.asarray(pack["fields"]).shape != expected_fields:
        raise ValueError(
            f"pack fields shape={np.asarray(pack['fields']).shape} != {expected_fields}"
        )
    expected_scaler = (4, LOOKBACK, len(FM.FIELDS))
    if scaler.shape != expected_scaler or not np.isfinite(scaler).all():
        raise ValueError(
            f"scaler 非有限或 shape 不匹配: {scaler.shape} != {expected_scaler}"
        )

    # 下划线字段仅为本进程的规范化视图，不参与 pack identity。
    pack["_dates_day"] = dates_day
    pack["_symbols_text"] = symbols
    pack["_symbol_pos"] = {symbol: i for i, symbol in enumerate(symbols)}
    pack["_feature_eligibility_bool"] = eligibility
    pack["_scaler_float32"] = scaler
    _pack_cache = pack
    return pack


def _log_warning(message: str) -> None:
    warnings.warn(message, RuntimeWarning, stacklevel=2)
    log_dir = ROUND_DIR / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        with (log_dir / "inference_warnings.log").open("a", encoding="utf-8") as f:
            f.write(message + "\n")
    except OSError:
        pass


def _canonical_frame(data: dict, matrix_name: str) -> pd.DataFrame:
    """校验单个依赖矩阵的日期/证券轴，不做排序或去重修复。"""
    if matrix_name not in data:
        raise KeyError(f"缺依赖矩阵 {matrix_name}")
    frame = data[matrix_name]
    if not isinstance(frame, pd.DataFrame):
        raise TypeError(f"{matrix_name} 必须是 DataFrame，实际 {type(frame).__name__}")
    if isinstance(frame.index, pd.MultiIndex):
        raise ValueError(f"{matrix_name} calc 输入不得保留 MultiIndex")
    try:
        dates = pd.DatetimeIndex(pd.to_datetime(frame.index, errors="raise"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{matrix_name} 日期轴不可解析") from exc
    if dates.tz is not None:
        dates = dates.tz_localize(None)
    if dates.hasnans or not dates.is_unique or not dates.is_monotonic_increasing:
        raise ValueError(f"{matrix_name} 日期轴含 NaT、重复或非单调")
    if len(dates) and not (dates == dates.normalize()).all():
        raise ValueError(f"{matrix_name} 日期轴必须规范到自然日")

    if isinstance(frame.columns, pd.MultiIndex) or np.asarray(frame.columns).ndim != 1:
        raise ValueError(f"{matrix_name} symbol 轴必须是一维")
    symbols = _symbols_as_text(frame.columns)
    if len(set(symbols.tolist())) != len(symbols):
        raise ValueError(f"{matrix_name} symbol 轴规范化后含重复值")
    normalized = frame.copy(deep=False)
    normalized.index = dates
    normalized.columns = symbols
    return normalized


def _build_fields(
        data: dict, pack: dict,
        ) -> tuple[np.ndarray, np.ndarray, list[str], pd.DatetimeIndex]:
    """Build exact [open, high, low, close, volume, direct ohlc4] fields."""
    matrix_names = (
        FM.MX_OPEN, FM.MX_HIGH, FM.MX_LOW, FM.MX_CLOSE, FM.MX_VOLUME,
    )
    frames = {name: _canonical_frame(data, name) for name in matrix_names}
    date_axis = frames[FM.MX_CLOSE].index
    if date_axis.empty:
        raise ValueError("close date axis is empty")
    symbols = pack["_symbols_text"]
    if not len(symbols):
        raise ValueError("pack symbol axis is empty")

    aligned: dict[str, pd.DataFrame] = {}
    for name, frame in frames.items():
        missing_dates = date_axis.difference(frame.index)
        if len(missing_dates):
            preview = [str(ts.date()) for ts in missing_dates[:3]]
            raise ValueError(
                f"{name} misses {len(missing_dates)} close-axis dates; sample={preview}"
            )
        aligned[name] = frame.reindex(index=date_axis, columns=symbols)

    def array(matrix_name: str) -> np.ndarray:
        return aligned[matrix_name].to_numpy(dtype=np.float64)

    open_arr = array(FM.MX_OPEN)
    high_arr = array(FM.MX_HIGH)
    low_arr = array(FM.MX_LOW)
    close_arr = array(FM.MX_CLOSE)
    volume_arr = array(FM.MX_VOLUME)
    ohlc4_arr = (open_arr + high_arr + low_arr + close_arr) / 4.0
    fields = np.stack(
        [open_arr, high_arr, low_arr, close_arr, volume_arr, ohlc4_arr],
        axis=2,
    ).astype(np.float32)
    FM.validate_feature_panel_contract(fields)
    return fields, close_arr.astype(np.float32), symbols.tolist(), date_axis

def _manifest_day(manifest: dict, field: str, ckpt_path: Path) -> pd.Timestamp:
    try:
        value = pd.Timestamp(manifest[field])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"checkpoint {field} 日期非法: {ckpt_path}") from exc
    if pd.isna(value) or value.tzinfo is not None or value != value.normalize():
        raise ValueError(f"checkpoint {field} 必须是无时区自然日: {ckpt_path}")
    return value


def _checkpoint_path(model_year: int, seed: int) -> Path:
    return CKPT_ROOT / str(model_year) / f"seed_{seed}.pt"


def _required_checkpoint_manifest() -> set[str]:
    """镜像 train_r1._required_checkpoint_manifest 的完整正式权重 schema。"""
    return {
        "schema_version", "path", "variant", "model_year", "seed",
        "alpha_count", "risk_count", "code_sha256", "pack_sha256",
        "best_val_r2", "best_epoch",
        "initial_warm_start", "resume_epoch", "previous_checkpoint",
        "previous_checkpoint_sha256", "train_asof", "label_cutoff",
        "serving_start", "serving_end", "symbol_universe_asof",
        "eligibility_policy", "scaler_path", "scaler_sha256", "recipe",
    }


def _validate_checkpoint_manifest(
        manifest: dict, model_year: int, seed: int, pack: dict, ckpt_path: Path,
        ) -> None:
    """验证 checkpoint 身份、PIT 时间边界与 scaler/eligibility 血缘。"""
    missing = _required_checkpoint_manifest() - set(manifest)
    if missing:
        raise ValueError(f"checkpoint manifest 缺字段 {sorted(missing)}: {ckpt_path}")

    expected_code = _current_code_sha256()
    identity = (
        manifest["schema_version"], manifest["path"], manifest["variant"],
        manifest["model_year"], manifest["seed"],
        manifest["alpha_count"], manifest["risk_count"], manifest["code_sha256"],
        manifest["pack_sha256"],
    )
    expected_identity = (
        CHECKPOINT_SCHEMA_VERSION, PATH_NAME, VARIANT, model_year, seed,
        FM.N_ALPHA, FM.N_RISK, expected_code, pack["pack_sha256"],
    )
    if identity != expected_identity:
        raise ValueError(
            f"checkpoint 身份不匹配: {identity} != {expected_identity}: {ckpt_path}"
        )

    try:
        best_r2 = float(manifest["best_val_r2"])
        best_epoch = int(manifest["best_epoch"])
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"checkpoint best 指标不可解析: {ckpt_path}") from exc
    if not np.isfinite(best_r2) or best_epoch < 1:
        raise ValueError(
            f"checkpoint best 无效: R2={best_r2}, epoch={best_epoch}: {ckpt_path}"
        )
    resume_epoch = manifest["resume_epoch"]
    if resume_epoch is not None and (
            isinstance(resume_epoch, bool)
            or not isinstance(resume_epoch, (int, np.integer))
            or int(resume_epoch) < 1):
        raise ValueError(f"checkpoint resume_epoch 非法: {resume_epoch!r}: {ckpt_path}")
    if not isinstance(manifest["recipe"], str) or not manifest["recipe"].strip():
        raise ValueError(f"checkpoint recipe 为空/非法: {ckpt_path}")

    if model_year == FIRST_MODEL_YEAR:
        expected_cold_start = f"cold-start@{FIRST_MODEL_YEAR}"
        if manifest["initial_warm_start"] != expected_cold_start:
            raise ValueError(
                f"{model_year} 非 clean cold-start: "
                f"{manifest['initial_warm_start']!r} != {expected_cold_start!r}"
            )
        if (manifest["previous_checkpoint"] is not None
                or manifest["previous_checkpoint_sha256"] is not None):
            raise ValueError(f"{model_year} cold-start 不应有 previous checkpoint 血缘")
    else:
        previous = _checkpoint_path(model_year - 1, seed)
        expected_previous = previous.relative_to(CKPT_ROOT).as_posix()
        expected_name = f"seed_{seed}.pt"
        warm_start = manifest["initial_warm_start"]
        if not isinstance(warm_start, str) or not warm_start.startswith(
                f"warm-start←{expected_name}("):
            raise ValueError(
                f"{model_year} initial_warm_start 未承接上一年同 seed: {warm_start!r}"
            )
        if manifest["previous_checkpoint"] != expected_previous:
            raise ValueError(
                f"{model_year} previous_checkpoint={manifest['previous_checkpoint']!r} "
                f"!= {expected_previous!r}"
            )
        if not previous.is_file():
            raise FileNotFoundError(f"{model_year} 上一年 checkpoint 缺失: {previous}")
        _require_sha256(
            manifest["previous_checkpoint_sha256"],
            field="previous_checkpoint_sha256",
        )
        actual_previous_sha = _sha256_file(previous)
        if manifest["previous_checkpoint_sha256"] != actual_previous_sha:
            raise ValueError(
                f"{model_year} previous_checkpoint_sha256 与实际上一年文件不一致"
            )

    label_cutoff = _manifest_day(manifest, "label_cutoff", ckpt_path)
    train_asof = _manifest_day(manifest, "train_asof", ckpt_path)
    serving_start = _manifest_day(manifest, "serving_start", ckpt_path)
    serving_end = _manifest_day(manifest, "serving_end", ckpt_path)
    universe_asof = _manifest_day(manifest, "symbol_universe_asof", ckpt_path)
    if not (label_cutoff <= train_asof < serving_start <= serving_end <= universe_asof):
        raise ValueError(
            "checkpoint PIT 时间边界非法: "
            f"label={label_cutoff.date()} train={train_asof.date()} "
            f"serving={serving_start.date()}→{serving_end.date()} "
            f"universe={universe_asof.date()}: {ckpt_path}"
        )
    if train_asof.year != model_year - 1:
        raise ValueError(
            f"checkpoint train_asof={train_asof.date()} 不属于验证年 {model_year - 1}"
        )

    pack_days = pd.DatetimeIndex(pack["_dates_day"].astype("datetime64[ns]"))
    year_days = pack_days[pack_days.year == model_year]
    if year_days.empty:
        raise ValueError(f"pack 不含 model_year={model_year} 日期")
    expected_start = pd.Timestamp(year=model_year, month=1, day=1)
    expected_end = year_days[-1]
    expected_universe = pack_days[-1]
    if serving_start != expected_start or serving_end != expected_end:
        raise ValueError(
            "checkpoint serving 年度边界不匹配: "
            f"{serving_start.date()}→{serving_end.date()} != "
            f"{expected_start.date()}→{expected_end.date()}"
        )
    if universe_asof != expected_universe:
        raise ValueError(
            f"symbol_universe_asof={universe_asof.date()} != pack={expected_universe.date()}"
        )
    if (model_year != FIRST_MODEL_YEAR
            and not (PUBLISH_START <= serving_start <= serving_end <= PUBLISH_END)):
        raise ValueError(
            f"checkpoint serving 超出发布边界 {PUBLISH_START.date()}→{PUBLISH_END.date()}"
        )
    if manifest["eligibility_policy"] != ELIGIBILITY_POLICY:
        raise ValueError(f"checkpoint eligibility_policy 漂移: {ckpt_path}")
    if manifest["scaler_path"] != SCALER_RELATIVE_PATH:
        raise ValueError(
            f"checkpoint scaler_path={manifest['scaler_path']!r} "
            f"!= {SCALER_RELATIVE_PATH!r}"
        )
    expected_scaler_sha = hashlib.sha256(
        np.ascontiguousarray(pack["scaler"]).view(np.uint8)
    ).hexdigest()
    _require_sha256(manifest["scaler_sha256"], field="scaler_sha256")
    if manifest["scaler_sha256"] != expected_scaler_sha:
        raise ValueError(f"checkpoint scaler_sha256 漂移: {ckpt_path}")


def _load_models(model_year: int, pack: dict) -> list[torch.nn.Module]:
    """严格加载指定年份的五个 checkpoint；任一身份漂移即整体拒绝。"""
    paths = [
        _checkpoint_path(model_year, seed) for seed in FM.SEEDS
    ]
    missing_paths = [str(path) for path in paths if not path.exists()]
    if missing_paths:
        raise FileNotFoundError(
            f"缺 {len(missing_paths)}/{len(FM.SEEDS)} 个 checkpoint: {missing_paths}"
        )

    models: list[torch.nn.Module] = []
    for seed in FM.SEEDS:
        ckpt_path = _checkpoint_path(model_year, seed)
        ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
        if not isinstance(ckpt, dict) or not isinstance(ckpt.get("state_dict"), dict):
            raise ValueError(f"checkpoint state_dict 缺失/非法: {ckpt_path}")
        manifest = ckpt.get("manifest")
        if not isinstance(manifest, dict):
            raise ValueError(f"checkpoint manifest 缺失/非法: {ckpt_path}")
        _validate_checkpoint_manifest(manifest, model_year, seed, pack, ckpt_path)
        FM.validate_model_state_dict(
            ckpt["state_dict"], context=f"checkpoint {ckpt_path}"
        )
        model = FM.UsAbcmModel(path=PATH_NAME)
        model.load_state_dict(ckpt["state_dict"], strict=True)
        model.eval()
        models.append(model)
    if len(models) != len(FM.SEEDS):
        raise RuntimeError(f"必须 exact 5 seed，实际仅加载 {len(models)}")
    return models


def _serving_eligibility(pack: dict, current_t: pd.Timestamp,
                         symbols: list[str]) -> np.ndarray:
    """仅从 pack.feature_eligibility 按 (T, symbol) 映射 serving mask。"""
    target_day = np.datetime64(current_t.tz_localize(None).date(), "D") \
        if current_t.tzinfo is not None else np.datetime64(current_t.date(), "D")
    dates = pack["_dates_day"]
    pos = int(np.searchsorted(dates, target_day))
    if pos >= len(dates) or dates[pos] != target_day:
        raise KeyError(f"pack feature_eligibility 缺日期 {target_day}")

    symbol_pos = pack["_symbol_pos"]
    row = pack["_feature_eligibility_bool"][pos]
    mask = np.zeros(len(symbols), dtype=bool)
    for i, symbol in enumerate(symbols):
        source_pos = symbol_pos.get(str(symbol))
        if source_pos is not None:
            mask[i] = row[source_pos]
    return mask


class Factor(BaseFactor):
    factor_code = "US_ABCM_RGRU_COMBINED"
    factor_name = "ABCM式GRU深度学习合成因子(美股)"
    author = "panyue"
    version = "0.3.14-r3-ex-atri"
    category = "other"
    market = "US_STOCK"
    frequency = "D"
    description = "150日weekly [open,high,low,close,volume,ohlc4]六维日线经 faithful ResNet1D+双向GRU+16α/16risk ASTGNN 打分的美股因子"
    origin = "self_built"

    dependencies = (
        Dependency(FM.MX_OPEN, window=FM.HISTORY_WINDOW_BARS),
        Dependency(FM.MX_HIGH, window=FM.HISTORY_WINDOW_BARS),
        Dependency(FM.MX_LOW, window=FM.HISTORY_WINDOW_BARS),
        Dependency(FM.MX_CLOSE, window=FM.HISTORY_WINDOW_BARS),
        Dependency(FM.MX_VOLUME, window=FM.HISTORY_WINDOW_BARS),
    )

    masks = ()

    post_processing = (
        MAD_WINSORIZE_3SIGMA,
        STANDARDIZE_RANK,
    )

    def handle_artifacts(self, request):
        if "train" in request.commands:
            years = request.commands["train"]
            return FactorArtifactResponse(
                skip_score=True,
                message=(
                    "r3 daily/weekly 训练经 exploration/train_r1.py 显式选择 path 执行; "
                    "calc() 不隐式训练. 口径: 16α/16risk、out-last、无 projection、"
                    "rank_cdf(fwd_short/long)、raw fwd_long val R²、fp32、无 min-epoch warmup."
                ),
                metrics={
                    "variant": VARIANT,
                    "seeds": list(FM.SEEDS),
                    "n_alpha": FM.N_ALPHA,
                    "n_risk": FM.N_RISK,
                    "seq_len": LOOKBACK,
                    "checkpoint_dir": str(CKPT_ROOT),
                    "years": list(years) if isinstance(years, list) else [str(years)],
                },
            )
        if "infer" in request.commands:
            return FactorArtifactResponse(
                skip_score=True,
                message="r3 path-specific serving 推理由 exploration/train_r1.py infer 执行.",
            )
        if "formal" in request.commands:
            return FactorArtifactResponse(
                skip_score=True,
                message="r3 path-specific formal 经 exact 5 seed raw alpha_pred 等权合成.",
            )
        return None

    def calc(self, data):
        """逐 bar 推理: 加载 checkpoint → 构建 150 日样本 → 模型前向 → alpha_mean 跨 seed 等权.

        checkpoint 缺失时返回 NaN 并写 warning (SPEC §4.3).
        """
        close_obj = data.get(FM.MX_CLOSE) if isinstance(data, dict) else None
        output_index = close_obj.columns if isinstance(close_obj, pd.DataFrame) else []
        output = pd.Series(np.nan, index=output_index, dtype=np.float64)

        try:
            pack = _load_pack()
        except Exception as exc:
            _log_warning(
                f"{VARIANT}: pack 身份/内容校验失败: error={exc}"
            )
            return output

        try:
            fields, close, syms, date_axis = _build_fields(data, pack)
        except Exception as exc:
            _log_warning(
                f"{VARIANT}: 固定 pack 截面/close 日期轴构建失败: error={exc}"
            )
            return output

        current_t = pd.Timestamp(date_axis[-1])
        if not (PUBLISH_START <= current_t <= PUBLISH_END):
            _log_warning(
                f"{VARIANT}: T={current_t.date()} 超出发布边界 "
                f"{PUBLISH_START.date()}→{PUBLISH_END.date()}，返回 NaN"
            )
            return output
        model_year = int(current_t.year)

        if fields.size == 0 or len(fields) < LOOKBACK:
            _log_warning(
                f"{VARIANT}: 数据不足: fields={fields.shape} need>={LOOKBACK}"
            )
            return output

        try:
            models = _load_models(model_year, pack)
        except Exception as exc:
            _log_warning(
                f"{VARIANT}: exact 5 seed checkpoint/血缘校验失败: "
                f"T={current_t.date()} year={model_year} ckpt_dir={CKPT_ROOT} error={exc}"
            )
            return output

        t = len(fields) - 1
        x_np, _ = FM.build_feature_path_sample(
            fields, close, t, pack["_scaler_float32"], path=PATH_NAME
        )
        try:
            mask_np = _serving_eligibility(pack, current_t, syms)
        except (KeyError, ValueError) as exc:
            _log_warning(f"{VARIANT}: serving mask 映射失败: {exc}")
            return output
        if mask_np.sum() < FM.MIN_CROSS_SECTION:
            _log_warning(
                f"{VARIANT}: 有效截面不足: mask_sum={int(mask_np.sum())} "
                f"< {FM.MIN_CROSS_SECTION} T={current_t.date()}"
            )
            return output

        x = torch.from_numpy(x_np)
        seed_scores: list[np.ndarray] = []
        with torch.no_grad():
            for model in models:
                out = model(x)
                score = out["alpha_pred"].numpy().astype(np.float64)
                score[~mask_np] = np.nan
                seed_scores.append(score)

        # exact 5 seed 的 raw alpha_pred 算术均值；rank 由 BaseFactor post_processing 统一执行。
        combined = pd.Series(np.mean(np.stack(seed_scores, axis=0), axis=0), index=syms)
        # FactorRunner 可能请求 pack universe 的子集；模型仍用完整截面，仅发布请求交集。
        common = output.index.intersection(combined.index, sort=False)
        output.loc[common] = combined.reindex(common).to_numpy()
        return output
