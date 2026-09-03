"""价格湍流月度线性模型训练器。

本文件只负责 deterministic 的训练与安全产物落盘。特征公式、样本资格和
PIT 语义的唯一事实源是同级 ``factor.py``；本训练器通过临时 ``BaseFactor``
collector 和 :func:`quant_core.factor.execute_factor` 回放，不复制任何特征公式。

研究流程::

    plan -> build-upstreams -> build-features -> train-month/train-range

模型产物沿用 ``.pt`` 后缀以兼容 AQH artifact 路由，但内容是
``numpy.savez`` 的纯数值/UTF-8 manifest，读取时强制 ``allow_pickle=False``。
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import importlib.util
import inspect
import json
import os
import sys
import tempfile
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Final

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression, Ridge

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.factor import BaseFactor, Dependency, execute_factor, load_factor_classes
from quant_core.matrix import MatrixAdapter
from quant_core.matrix.event_state import sparse_observation_asof_to_calendar

SPEC_VERSION: Final = "0.1.7"
CHECKPOINT_VERSION: Final = "price_turbulence_hazard_npz_v2"
RESEARCH_START: Final = pd.Timestamp("2010-03-31")
OOS_START: Final = pd.Timestamp("2018-01-02")
SPEC_END: Final = pd.Timestamp("2026-06-02")
LABEL_HORIZON: Final = 20
PAST_WINDOW: Final = 20
PAST_QUANTILE_WINDOW: Final = 756
PAST_QUANTILE_MIN_PERIODS: Final = 504
GLOBAL_STRIDE: Final = 5
MIN_TRAIN_DAYS: Final = 1260
VALIDATION_DAYS: Final = 252
PURGE_DAYS: Final = 20
MAD_NORMALIZATION: Final = 1.4826
STAGE_FEATURE_COUNTS: Final = (29, 47, 78, 101)
RIDGE_ALPHAS: Final = (0.01, 0.1, 1.0, 10.0, 100.0)
LOGISTIC_CS: Final = (0.01, 0.1, 1.0, 10.0)
LOGISTIC_MAX_ITER: Final = 12_000
MAX_PROJECTED_COLUMNS: Final = 512
CACHE_NAME: Final = "price_turbulence_hazard_linear"
ARTIFACT_FORMAT: Final = "aqh_numpy_linear_monthly_v1"
CALENDAR_MATRIX: Final = "ricequant_cn_all_market_trading_calendar_1d_is_open"
MEMBERSHIP_MATRICES: Final = (
    "gild_cn_eq_stock_universe_1d_csi800_member",
    "gild_cn_eq_stock_universe_1d_csi1000_member",
    "gild_cn_eq_stock_universe_1d_csi2000_member",
)
MARKET_STATE_FIELD: Final = "__PT_MARKET_STATE__"
MARKET_STATE_HISTORY: Final = 799

_AUX_COLUMNS: Final = (
    "q",
    "log_q",
    "log_pe",
    "past_turbulence",
    "eligible",
)
_FEATURE_AUX_COLUMNS: Final = ("eligible",)
_SNAPSHOT_HELPER_NAMES: Final = (
    "build_training_snapshot",
    "build_feature_snapshot",
    "training_snapshot",
)
_INPUT_WATERMARK_CACHE: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
_ARTIFACT_REGISTRY_LOCK = threading.Lock()


class TrainingContractError(RuntimeError):
    """``factor.py`` 与训练器的显式契约不一致。"""


class MissingResearchCacheError(FileNotFoundError):
    """训练所需的可重建 research cache 不完整。"""


def _canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write_bytes(path: Path, payload: bytes, *, overwrite: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not overwrite:
        raise FileExistsError(f"拒绝覆盖已有产物: {path}")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        dir_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _atomic_write_json(path: Path, value: Any, *, overwrite: bool = True) -> None:
    _atomic_write_bytes(path, _canonical_json_bytes(value) + b"\n", overwrite=overwrite)


def _npz_bytes(arrays: Mapping[str, np.ndarray]) -> bytes:
    """生成无 object dtype 的确定性安全 NPZ 字节。"""

    for name, array in arrays.items():
        if np.asarray(array).dtype.hasobject:
            raise TypeError(f"artifact array {name!r} 不允许 object dtype")
    with tempfile.TemporaryFile() as handle:
        np.savez(handle, **{key: np.asarray(value) for key, value in sorted(arrays.items())})
        handle.seek(0)
        return handle.read()


def _load_safe_npz(path: Path) -> dict[str, np.ndarray]:
    with np.load(path, allow_pickle=False) as loaded:
        return {name: loaded[name].copy() for name in loaded.files}


def _payload_hash(payload: Mapping[str, np.ndarray]) -> str:
    """与 factor.py loader 相同的 dtype/shape/content 语义哈希。"""

    digest = hashlib.sha256()
    for name in sorted(payload):
        array = np.ascontiguousarray(np.asarray(payload[name]))
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(array.dtype.str.encode("ascii"))
        digest.update(b"\0")
        digest.update(_canonical_json_bytes(list(array.shape)))
        digest.update(b"\0")
        digest.update(array.tobytes(order="C"))
    return digest.hexdigest()


def _normalise_dates(values: Iterable[Any]) -> pd.DatetimeIndex:
    dates = pd.DatetimeIndex(pd.to_datetime(list(values))).tz_localize(None)
    return dates.drop_duplicates().sort_values()


def _biz_axis(index: pd.Index) -> pd.DatetimeIndex:
    if isinstance(index, pd.MultiIndex):
        names = list(index.names)
        level = names.index("biz_date") if "biz_date" in names else len(names) - 1
        return pd.DatetimeIndex(pd.to_datetime(index.get_level_values(level))).tz_localize(None)
    return pd.DatetimeIndex(pd.to_datetime(index)).tz_localize(None)


def _flatten_daily_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """把 ann/biz 双索引的行情 matrix 投影成日频；绝不做前填。"""

    out = frame.copy()
    if isinstance(out.index, pd.MultiIndex):
        ann_level = 0
        biz_level = out.index.names.index("biz_date") if "biz_date" in out.index.names else -1
        ann = pd.DatetimeIndex(pd.to_datetime(out.index.get_level_values(ann_level))).tz_localize(None)
        biz = pd.DatetimeIndex(pd.to_datetime(out.index.get_level_values(biz_level))).tz_localize(None)
        if not ann.equals(biz):
            raise TrainingContractError("交易日历依赖必须满足 ann_date == biz_date")
        out.index = biz
    else:
        out.index = pd.DatetimeIndex(pd.to_datetime(out.index)).tz_localize(None)
    if out.index.has_duplicates or not out.index.is_monotonic_increasing:
        raise TrainingContractError("交易日历依赖 index 必须唯一且单调递增")
    return out


def global_anchor_dates(calendar: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """从冻结的 2010-03-31 起点生成全局 ``position % 5 == 0`` 网格。"""

    cal = _normalise_dates(calendar)
    start = int(cal.searchsorted(RESEARCH_START, side="left"))
    if start >= len(cal) or cal[start] != RESEARCH_START:
        raise TrainingContractError(f"交易日历缺少全局锚点起始日 {RESEARCH_START.date()}")
    positions = np.arange(start, len(cal), dtype=np.int64)
    keep = (positions - start) % GLOBAL_STRIDE == 0
    return cal[positions[keep]]


def equal_date_weights(dates: Sequence[Any]) -> np.ndarray:
    """使每个 anchor date 的总权重相等，并把样本均值归一到 1。"""

    axis = pd.DatetimeIndex(pd.to_datetime(dates)).tz_localize(None)
    if len(axis) == 0:
        return np.empty(0, dtype=np.float64)
    counts = pd.Series(np.ones(len(axis), dtype=np.int64), index=axis).groupby(level=0).sum()
    raw = np.asarray([1.0 / float(counts.loc[date]) for date in axis], dtype=np.float64)
    return raw / raw.mean()


def _month_bounds(month: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    period = pd.Period(month, freq="M")
    return period.start_time.normalize(), period.end_time.normalize()


def _month_sequence(start_month: str, end_month: str) -> list[str]:
    start = pd.Period(start_month, freq="M")
    end = pd.Period(end_month, freq="M")
    if end < start:
        raise ValueError("end_month 不能早于 start_month")
    return [str(item) for item in pd.period_range(start, end, freq="M")]


@dataclass(frozen=True)
class SchemaEntry:
    name: str
    is_missing_indicator: bool


@dataclass(frozen=True)
class FactorContract:
    module: ModuleType
    feature_schema: tuple[SchemaEntry, ...]
    stage_feature_counts: tuple[int, ...]
    dependencies: tuple[Dependency, ...]
    snapshot_helper: Callable[..., Any]
    terminal_factor_codes: frozenset[str]
    feature_schema_hash: str
    spec_hash: str
    code_hash: str
    research_source_sha256: str

    @property
    def feature_names(self) -> tuple[str, ...]:
        return tuple(entry.name for entry in self.feature_schema)

    @property
    def indicator_mask(self) -> np.ndarray:
        return np.asarray([entry.is_missing_indicator for entry in self.feature_schema], dtype=bool)


def _factor_path() -> Path:
    return Path(__file__).resolve().parent / "factor.py"


def _spec_path() -> Path:
    return Path(__file__).resolve().parents[1] / "SPEC.md"


def _artifact_output_dir() -> Path:
    return _factor_path().parent.parent / "artifacts" / "monthly"


def _load_module(path: Path) -> ModuleType:
    if not path.exists():
        raise FileNotFoundError(f"factor.py 尚未生成: {path}")
    name = f"_aqh_price_turbulence_factor_{_sha256_file(path)[:12]}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载 {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def _schema_entry(value: Any) -> SchemaEntry:
    if isinstance(value, str):
        return SchemaEntry(value, value.endswith("_missing") or value.endswith("_is_missing"))
    if isinstance(value, Mapping):
        name = str(value.get("name", ""))
        kind = str(value.get("kind", value.get("type", ""))).lower()
        flag = bool(value.get("is_missing_indicator", kind in {"missing", "indicator", "binary"}))
    else:
        name = str(getattr(value, "name", ""))
        kind = str(getattr(value, "kind", getattr(value, "type", ""))).lower()
        flag = bool(getattr(value, "is_missing_indicator", kind in {"missing", "indicator", "binary"}))
    if not name:
        raise TrainingContractError(f"无法从 feature schema 项解析名称: {value!r}")
    return SchemaEntry(name, flag or name.endswith("_missing") or name.endswith("_is_missing"))


def _find_snapshot_helper(module: ModuleType) -> Callable[..., Any]:
    for name in _SNAPSHOT_HELPER_NAMES:
        helper = getattr(module, name, None)
        if callable(helper):
            return helper
    raise TrainingContractError("factor.py 必须导出纯 helper: " + " / ".join(_SNAPSHOT_HELPER_NAMES))


def load_factor_contract() -> FactorContract:
    path = _factor_path()
    module = _load_module(path)
    raw_schema = getattr(module, "FEATURE_SCHEMA", None)
    if raw_schema is None:
        raw_schema = getattr(module, "FEATURE_NAMES", None)
    if raw_schema is None:
        raise TrainingContractError("factor.py 必须导出 FEATURE_SCHEMA 或 FEATURE_NAMES")
    schema = tuple(_schema_entry(item) for item in raw_schema)
    if len(schema) != STAGE_FEATURE_COUNTS[-1] or len({item.name for item in schema}) != len(schema):
        raise TrainingContractError(f"feature schema 必须含 {STAGE_FEATURE_COUNTS[-1]} 个唯一字段，收到 {len(schema)}")

    stage_counts = tuple(int(value) for value in getattr(module, "STAGE_FEATURE_COUNTS", STAGE_FEATURE_COUNTS))
    if stage_counts != STAGE_FEATURE_COUNTS:
        raise TrainingContractError(f"stage feature counts 必须为 {STAGE_FEATURE_COUNTS}，收到 {stage_counts}")

    raw_deps = getattr(module, "TRAINING_DEPENDENCIES", None)
    if raw_deps is None:
        raw_deps = getattr(module, "TERMINAL_DEPENDENCIES", None)
    classes = load_factor_classes(path)
    if raw_deps is None:
        raw_deps = classes[0].definition().dependencies
    preserve_fields = frozenset(str(value) for value in getattr(module, "PRESERVE_COLUMN_FIELDS", ()))
    dependencies = tuple(
        dataclasses.replace(dep, preserve_columns=True)
        if isinstance(dep, Dependency) and dep.field in preserve_fields and not dep.preserve_columns
        else dep
        if isinstance(dep, Dependency)
        else Dependency(str(dep), preserve_columns=str(dep) in preserve_fields)
        for dep in raw_deps
    )
    if not dependencies:
        raise TrainingContractError("training dependencies 不能为空")
    ordinary = [dep for dep in dependencies if not dep.preserve_columns]
    if not ordinary:
        raise TrainingContractError("至少需要一个 ordinary 股票截面 dependency 作为分桶基准")

    helper = _find_snapshot_helper(module)
    default_terminal = tuple(
        cls.factor_code for cls in classes if cls.__name__ in {"Factor", "PriceTurbulenceSeverityFactor"}
    )
    terminal = frozenset(
        str(code)
        for code in getattr(
            module,
            "TRAINING_TERMINAL_FACTOR_CODES",
            getattr(module, "TERMINAL_FACTOR_CODES", default_terminal),
        )
    )
    schema_payload = [dataclasses.asdict(item) for item in schema]
    calculated_schema_hash = _sha256_bytes(_canonical_json_bytes(schema_payload))
    declared_schema_hash = str(getattr(module, "FEATURE_SCHEMA_HASH", calculated_schema_hash))
    if declared_schema_hash != calculated_schema_hash:
        raise TrainingContractError("FEATURE_SCHEMA_HASH 与规范化 schema 不一致；请由 factor.py 单点修正")
    spec_path = _spec_path()
    spec_hash = _sha256_file(spec_path)
    declared_spec_hash = str(getattr(module, "SPEC_HASH", spec_hash))
    if declared_spec_hash != spec_hash:
        raise TrainingContractError("factor.py 的 SPEC_HASH 与当前 SPEC.md 不一致")
    hash_helper = getattr(module, "_current_code_hash", None)
    if not callable(hash_helper):
        raise TrainingContractError("factor.py 必须导出 _current_code_hash() 语义合同哈希")
    code_hash = str(hash_helper())
    if not code_hash:
        raise TrainingContractError("factor.py _current_code_hash() 返回空值")
    return FactorContract(
        module=module,
        feature_schema=schema,
        stage_feature_counts=stage_counts,
        dependencies=dependencies,
        snapshot_helper=helper,
        terminal_factor_codes=terminal,
        feature_schema_hash=declared_schema_hash,
        spec_hash=declared_spec_hash,
        code_hash=code_hash,
        research_source_sha256=_sha256_file(path),
    )


def _normalise_snapshot(value: Any, contract: FactorContract) -> pd.DataFrame:
    """把 factor.py 纯 helper 输出规范为 symbol × (101 features + aux)。"""

    if isinstance(value, pd.DataFrame):
        frame = value.copy()
    elif isinstance(value, Mapping):
        raw_features = value.get("features")
        if not isinstance(raw_features, pd.DataFrame):
            raise TrainingContractError("snapshot['features'] 必须是 symbol × feature DataFrame")
        frame = raw_features.copy()
        for column in _AUX_COLUMNS:
            if column not in value:
                raise TrainingContractError(f"snapshot 缺辅助字段 {column!r}")
            series = value[column]
            if np.isscalar(series):
                frame[column] = series
            else:
                frame[column] = pd.Series(series).reindex(frame.index)
    else:
        raw_features = getattr(value, "features", None)
        if not isinstance(raw_features, pd.DataFrame):
            raise TrainingContractError("snapshot helper 必须返回 DataFrame、mapping 或带 features 属性的对象")
        frame = raw_features.copy()
        for column in _AUX_COLUMNS:
            if not hasattr(value, column):
                raise TrainingContractError(f"snapshot 对象缺辅助字段 {column!r}")
            frame[column] = pd.Series(getattr(value, column)).reindex(frame.index)

    required = [*contract.feature_names, *_AUX_COLUMNS]
    missing = [name for name in required if name not in frame.columns]
    if missing:
        raise TrainingContractError(f"snapshot 缺字段: {missing[:12]}")
    if frame.index.has_duplicates:
        raise TrainingContractError("snapshot symbol index 不允许重复")
    return frame.loc[:, required]


def _call_snapshot_helper(helper: Callable[..., Any], data: Mapping[str, pd.DataFrame]) -> Any:
    signature = inspect.signature(helper)
    parameters = tuple(signature.parameters.values())
    if len(parameters) == 1:
        return helper(data)
    if "for_training" in signature.parameters:
        return helper(data, for_training=True)
    if "mode" in signature.parameters:
        return helper(data, mode="training")
    raise TrainingContractError(f"snapshot helper 签名必须是 helper(data)，或显式 for_training/mode；收到 {signature}")


def _market_state_columns(contract: FactorContract) -> tuple[str, ...]:
    style_names = tuple(str(value) for value in contract.module.STYLE_NAMES)
    return (
        *(f"style_innovation__{name}" for name in style_names),
        *(f"style_direction__{name}" for name in style_names),
        "wind_speed",
        "wind_rotation",
        "wind_acceleration",
        "style_sync_lmax",
        "style_sync_mean_abs_corr",
        "market_margin_intensity",
        "market_margin_coverage_count",
        "market_margin_coverage_floatcap_ratio",
        "topn_turnover_concentration",
        "market_turnover_crowding",
        "universe_member_count",
        "market_return",
    )


def _market_state_from_row(row: pd.Series, contract: FactorContract) -> dict[str, Any]:
    style_names = tuple(str(value) for value in contract.module.STYLE_NAMES)
    state: dict[str, Any] = {
        "style_innovation": pd.Series(
            [row[f"style_innovation__{name}"] for name in style_names],
            index=style_names,
            dtype=float,
        ),
        "style_direction": pd.Series(
            [row[f"style_direction__{name}"] for name in style_names],
            index=style_names,
            dtype=float,
        ),
    }
    for name in _market_state_columns(contract)[2 * len(style_names) :]:
        state[name] = float(row[name])
    return state


def _dedupe_dependencies(dependencies: Iterable[Dependency]) -> tuple[Dependency, ...]:
    result: dict[str, Dependency] = {}
    for dependency in dependencies:
        previous = result.get(dependency.field)
        if previous is None:
            result[dependency.field] = dependency
            continue
        result[dependency.field] = dataclasses.replace(
            dependency,
            window=max(previous.window, dependency.window),
            preserve_columns=previous.preserve_columns or dependency.preserve_columns,
        )
    return tuple(result.values())


def _stock_training_dependencies(contract: FactorContract) -> tuple[Dependency, ...]:
    module = contract.module
    skip = {module.F_ADJ, module.F_STYLE_RETURN}
    preserve_only = {module.F_CALENDAR, MARKET_STATE_FIELD}
    training_windows = {
        module.F_CLOSE: 1,
        module.F_TURNOVER_VALUE: 61,
        module.F_CIRCULATION_A: 1,
        module.F_MARGIN: 1,
        module.F_CSI800: 1,
        module.F_CSI1000: 1,
        module.F_CSI2000: 1,
        module.F_PAST: 1,
        module.F_RESIDUAL: 60,
        module.F_CALENDAR: 121,
    }
    dependencies: list[Dependency] = []
    for dependency in contract.dependencies:
        if dependency.field in skip:
            continue
        dependencies.append(
            dataclasses.replace(
                dependency,
                window=training_windows.get(dependency.field, dependency.window),
                preserve_columns=dependency.field in preserve_only,
                sparse_ffill=False,
            )
        )
    dependencies.append(Dependency(MARKET_STATE_FIELD, window=1, preserve_columns=True))
    return _dedupe_dependencies(dependencies)


def make_training_residual_collector(contract: FactorContract) -> type[BaseFactor]:
    """构造消费预计算市场收益的训练专用桶内风格残差 collector。"""

    module = contract.module
    collector_dependencies = (
        *(Dependency(field, window=2) for field in module.STYLE_FIELDS),
        Dependency(module.F_CLOSE, window=2),
        Dependency(module.F_ADJ, window=2),
        Dependency(module.F_STYLE_RETURN, window=1, preserve_columns=True),
        Dependency(MARKET_STATE_FIELD, window=1, preserve_columns=True),
    )

    class _TrainingResidualCollector(BaseFactor):
        factor_code = "__PT_TRAINING_STYLE_RESIDUAL_RETURN__"
        factor_name = "价格湍流训练期桶内风格残差收益"
        author = "panyue"
        version = SPEC_VERSION
        category = "momentum"
        market = "CN_STOCK"
        frequency = "D"
        description = "训练专用；复用预计算全市场收益并按投影股票桶计算风格残差"
        origin = "self_built"
        post_processing = ()
        dependencies = collector_dependencies

        def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
            columns = data[module.STYLE_FIELDS[0]].columns
            close = module._align_columns(data[module.F_CLOSE], columns)
            adjusted = close * module._align_columns(data[module.F_ADJ], columns)
            stock_return = adjusted.iloc[-1] / adjusted.iloc[-2] - 1.0

            exposure = module._style_exposure(data, columns)
            factor_return = module._style_frame(data[module.F_STYLE_RETURN]).iloc[-1]
            style_explained = (
                exposure.mul(factor_return, axis="columns")
                .sum(axis=1)
                .where(exposure.notna().all(axis=1) & factor_return.notna().all())
            )

            market_state = data[MARKET_STATE_FIELD]
            if "market_return" not in market_state.columns:
                raise TrainingContractError("训练期 market state 缺 market_return 列")
            stock_date = module._current_date(data)
            market_date = module._dates(market_state)[-1]
            if market_date != stock_date:
                raise TrainingContractError(
                    "训练期 residual 的 market_return 与股票窗口日期不一致："
                    f"stock={stock_date.date()} market={market_date.date()}"
                )
            market_return = float(pd.to_numeric(market_state["market_return"], errors="coerce").iloc[-1])
            return stock_return - market_return - style_explained

    _TrainingResidualCollector.__name__ = "PriceTurbulenceTrainingResidualCollector"
    _TrainingResidualCollector.__qualname__ = _TrainingResidualCollector.__name__
    return _TrainingResidualCollector


def make_state_collector(contract: FactorContract) -> type[BaseFactor]:
    """构造只生成5个逐日aux的轻量PIT collector。"""

    module = contract.module
    by_field = {dependency.field: dependency for dependency in contract.dependencies}
    equilibrium_field = module.EquilibriumLogQFactor.factor_code
    extra_fields = (
        module.F_PAST,
        module.F_ST,
        module.F_SUSPENDED,
        module.F_LISTED,
        module.F_CSI800,
        module.F_CSI1000,
        module.F_CSI2000,
        module.F_CALENDAR,
    )
    collector_dependencies = [
        Dependency(equilibrium_field, window=1),
        dataclasses.replace(
            by_field[module.F_CLOSE],
            window=1,
            preserve_columns=False,
            sparse_ffill=False,
        ),
    ]
    for field in extra_fields:
        dependency = by_field[field]
        collector_dependencies.append(
            dataclasses.replace(
                dependency,
                window=121 if field == module.F_CALENDAR else 1,
                preserve_columns=field == module.F_CALENDAR,
                sparse_ffill=False,
            )
        )
    collector_dependencies = list(_dedupe_dependencies(collector_dependencies))

    class _StateCollector(BaseFactor):
        factor_code = "__PT_STATE_COLLECTOR__"
        factor_name = "价格湍流逐日训练状态采集器"
        author = "panyue"
        version = SPEC_VERSION
        category = "other"
        market = "CN_STOCK"
        frequency = "D"
        description = "训练专用；逐日只生成q/logq/logPe/Vpast/eligible"
        origin = "self_built"
        post_processing = ()
        dependencies = tuple(collector_dependencies)

        def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
            log_q = module._last_series(data[equilibrium_field])
            columns = log_q.index
            close = module._last_series(data[module.F_CLOSE], columns)
            finite = pd.Series(
                np.isfinite(log_q.to_numpy(dtype=float))
                & np.isfinite(close.to_numpy(dtype=float))
                & close.gt(0.0).to_numpy(dtype=bool),
                index=columns,
                dtype=bool,
            )
            exponentiable = finite & log_q.le(np.log(np.finfo(np.float64).max))
            log_q = log_q.where(exponentiable)
            q = np.exp(log_q)
            log_pe = (np.log(close.where(finite)) - log_q).where(exponentiable)
            primitive = pd.DataFrame({"log_q": log_q}, index=columns)
            frame = pd.DataFrame(index=columns)
            frame["q"] = q
            frame["log_q"] = log_q
            frame["log_pe"] = log_pe
            frame["past_turbulence"] = module._last_series(data[module.F_PAST], columns)
            frame["eligible"] = module._eligibility_mask(data, primitive).astype(float)
            values = frame.loc[:, list(_AUX_COLUMNS)].to_numpy(dtype=np.float64)
            return pd.Series([tuple(row) for row in values], index=frame.index, dtype=object)

    _StateCollector.__name__ = "PriceTurbulenceStateCollector"
    _StateCollector.__qualname__ = _StateCollector.__name__
    return _StateCollector


def make_training_collector(
    contract: FactorContract,
    anchor_dates: pd.DatetimeIndex | None = None,
) -> type[BaseFactor]:
    """构造按512列股票桶执行、消费预计算市场状态的 PIT collector。"""

    feature_names = contract.feature_names
    module = contract.module
    collector_dependencies = _stock_training_dependencies(contract)
    anchors = None if anchor_dates is None else set(_normalise_dates(anchor_dates))

    class _TrainingCollector(BaseFactor):
        factor_code = "__PT_TRAINING_COLLECTOR__"
        factor_name = "价格湍流训练快照采集器"
        author = "panyue"
        version = SPEC_VERSION
        category = "quality"
        market = "CN_EQ"
        frequency = "1d"
        description = "仅供 train_linear.py 经 execute_factor 做 PIT 回放"
        origin = "self_built"
        dependencies = collector_dependencies
        post_processing = ()

        def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
            if anchors is not None and module._current_date(data) not in anchors:
                return pd.Series(dtype=object)
            market_row = data[MARKET_STATE_FIELD].iloc[-1]
            market_state = _market_state_from_row(market_row, contract)
            primitive = module._stock_features(data, market_state)
            features = module._assemble_feature_frame(primitive)
            frame = features.copy()
            frame["eligible"] = module._eligibility_mask(data, primitive).astype(float)
            values = frame.loc[:, [*feature_names, *_FEATURE_AUX_COLUMNS]].to_numpy(dtype=np.float64)
            payload = [tuple(row) for row in values]
            return pd.Series(payload, index=frame.index, dtype=object)

    _TrainingCollector.__name__ = "PriceTurbulenceTrainingCollector"
    _TrainingCollector.__qualname__ = _TrainingCollector.__name__
    return _TrainingCollector


def _ordinary_history_boundary_fields(factor_cls: type[BaseFactor]) -> tuple[str, ...]:
    """返回会参与 execute_factor 全局日期边界的普通依赖字段。"""

    return tuple(
        dependency.field for dependency in factor_cls.definition().dependencies if not dependency.preserve_columns
    )


class ProjectedLoader:
    """只通过 MatrixAdapter 读取；ordinary 字段强制真实投影不超过 512 列。"""

    def __init__(
        self,
        adapter: MatrixAdapter,
        bucket: Sequence[str],
        preserve_fields: Iterable[str],
        upstreams: Mapping[str, pd.DataFrame] | None = None,
        shared_preserved: dict[str, pd.DataFrame] | None = None,
        sparse_fields: Iterable[str] = (),
        calendar: pd.DatetimeIndex | None = None,
        nan_history_start_fields: Iterable[str] = (),
        history_start: pd.Timestamp | None = None,
    ) -> None:
        if len(bucket) > MAX_PROJECTED_COLUMNS:
            raise ValueError(f"projection bucket 超过 {MAX_PROJECTED_COLUMNS} 列")
        padded_fields = frozenset(nan_history_start_fields)
        if padded_fields and history_start is None:
            raise ValueError("nan_history_start_fields 非空时必须提供 history_start")
        self.adapter = adapter
        self.bucket = list(bucket)
        self.preserve_fields = frozenset(preserve_fields)
        self.upstreams = dict(upstreams or {})
        self.shared_preserved = shared_preserved if shared_preserved is not None else {}
        self.sparse_fields = frozenset(sparse_fields)
        self.calendar = calendar
        self.nan_history_start_fields = padded_fields
        self.history_start = None if history_start is None else pd.Timestamp(history_start)
        self.local: dict[str, pd.DataFrame] = {}
        self._aqh_matrix_root = adapter.matrix_root
        self._aqh_code_style = adapter.code_style
        self._aqh_matrix_adapter = adapter

    def __call__(self, field: str) -> pd.DataFrame:
        if field in self.upstreams:
            return self.upstreams[field]
        if field in self.preserve_fields:
            if field not in self.shared_preserved:
                self.shared_preserved[field] = self.adapter.load_frame(
                    field,
                    columns=None,
                    warn_stale=False,
                    translate_output=True,
                )
            return self.shared_preserved[field]
        if field not in self.local:
            frame = self.adapter.load_frame(
                field,
                columns=self.bucket,
                warn_stale=False,
                translate_output=True,
            )
            if field in self.sparse_fields:
                if self.calendar is None:
                    raise TrainingContractError(f"稀疏投影字段 {field} 缺显式交易日历")
                if isinstance(frame.index, pd.MultiIndex):
                    frame = frame.sort_index().reset_index(level="biz_date", drop=True)
                    frame = frame[~frame.index.duplicated(keep="last")]
                frame = sparse_observation_asof_to_calendar(frame, self.calendar)
            if field in self.nan_history_start_fields:
                frame = _prepend_nan_history_boundary(frame, self.history_start)
            self.local[field] = frame
            if self.local[field].shape[1] > MAX_PROJECTED_COLUMNS:
                raise TrainingContractError(f"ordinary field {field} 投影后仍有 {self.local[field].shape[1]} 列")
        return self.local[field]


def _prepend_nan_history_boundary(
    frame: pd.DataFrame,
    history_start: pd.Timestamp | None,
) -> pd.DataFrame:
    """为晚起点可空字段补一个全 NaN 边界行，不伪造历史观测。"""

    if history_start is None:
        raise ValueError("history_start 不能为空")
    boundary = pd.Timestamp(history_start).normalize()
    if len(frame.index):
        index = frame.index
        if isinstance(index, pd.MultiIndex):
            level = "ann_date" if "ann_date" in index.names else index.names[0]
            dates = pd.to_datetime(index.get_level_values(level), errors="coerce")
        else:
            dates = pd.to_datetime(index, errors="coerce")
        finite_dates = pd.DatetimeIndex(dates[~pd.isna(dates)])
        if len(finite_dates) and finite_dates.min().normalize() <= boundary:
            return frame

    if isinstance(frame.index, pd.MultiIndex):
        if frame.index.nlevels != 2:
            raise TrainingContractError("NaN历史边界只支持双索引 matrix")
        boundary_index: pd.Index = pd.MultiIndex.from_tuples([(boundary, boundary)], names=frame.index.names)
    else:
        boundary_index = pd.DatetimeIndex([boundary], name=frame.index.name)
    expanded_index = boundary_index.append(frame.index)
    return frame.reindex(expanded_index).sort_index()


def _symbol_buckets(adapter: MatrixAdapter, contract: FactorContract) -> list[list[str]]:
    del contract
    union: set[str] = set()
    for matrix_name in MEMBERSHIP_MATRICES:
        info = adapter.list_columns(matrix_name, warn_stale=False)
        union.update(str(symbol) for symbol in info["data_columns"])
    symbols = sorted(
        symbol
        for symbol in union
        if str(symbol).upper().endswith((".SH", ".SZ")) and not str(symbol).upper().endswith(".BJ")
    )
    if not symbols:
        raise TrainingContractError("三张 GILD membership schema 并集没有 .SH/.SZ 股票列")
    return [symbols[pos : pos + MAX_PROJECTED_COLUMNS] for pos in range(0, len(symbols), MAX_PROJECTED_COLUMNS)]


def _calendar(adapter: MatrixAdapter, contract: FactorContract) -> pd.DatetimeIndex:
    del contract
    frame = adapter.load_frame(
        CALENDAR_MATRIX,
        columns=["cn"],
        warn_stale=False,
        translate_output=True,
    )
    daily = _flatten_daily_frame(frame)
    if "cn" not in daily.columns:
        raise TrainingContractError(f"显式交易日历 {CALENDAR_MATRIX} 缺 cn 列")
    return daily.index[daily["cn"].eq(1.0)]


def _cache_writer() -> CacheWriter:
    return CacheWriter("panyue", "factor", CACHE_NAME)


def _preserve_fields(contract: FactorContract) -> set[str]:
    fields = {dep.field for dep in contract.dependencies if dep.preserve_columns}
    fields.update(str(value) for value in getattr(contract.module, "PRESERVE_COLUMN_FIELDS", ()))
    for cls in load_factor_classes(_factor_path()):
        fields.update(dep.field for dep in cls.definition().dependencies if dep.preserve_columns)
    return fields


def _cache_token(prefix: str, start: pd.Timestamp, end: pd.Timestamp, bucket: int) -> str:
    return f"{prefix}__{start:%Y%m%d}__{end:%Y%m%d}__b{bucket:03d}"


def _build_contract_token(start: pd.Timestamp, end: pd.Timestamp) -> str:
    return f"build_contract__{start:%Y%m%d}__{end:%Y%m%d}"


def _ensure_resumable_build_contract(
    writer: CacheWriter,
    token: str,
    payload: Mapping[str, Any],
    *,
    overwrite: bool,
    resume: bool,
    related_paths: Sequence[Path],
) -> Path:
    """冻结一次 feature build 的代码、schema、分桶与 matrix 水位。"""

    target = writer.root / f"{token}.parquet"
    payload_json = _canonical_json_bytes(payload).decode("utf-8")
    if target.exists():
        current = pd.read_parquet(target)
        if current.shape != (1, 1) or current.columns.tolist() != ["payload_json"]:
            raise TrainingContractError(f"build contract 格式无效: {target}")
        current_json = str(current.iloc[0, 0])
        if current_json != payload_json:
            if resume or not overwrite:
                raise TrainingContractError(
                    "已有 feature build contract 与当前代码/SPEC/matrix 水位不一致；"
                    "禁止 --resume 混用，需新建研究缓存或显式 --overwrite"
                )
        else:
            if resume:
                return target
            if not overwrite:
                raise FileExistsError(f"拒绝覆盖已有 build contract: {target}")
    elif resume and any(path.exists() for path in related_paths):
        raise TrainingContractError("发现既有 feature/market cache 但缺 build contract，禁止无审计续跑")
    return writer.write_indicator(
        token,
        pd.DataFrame({"payload_json": [payload_json]}),
    )


def _load_resumable_market_state(
    path: Path,
    contract: FactorContract,
    *,
    required_start: pd.Timestamp,
    required_end: pd.Timestamp,
    content_end: pd.Timestamp,
) -> pd.DataFrame:
    state = pd.read_parquet(path)
    state.index = pd.DatetimeIndex(pd.to_datetime(state.index), name="date")
    expected = list(_market_state_columns(contract))
    if state.columns.tolist() != expected or state.index.has_duplicates:
        raise TrainingContractError("resume market cache schema/index 无效")
    if state.empty or state.index.min() > required_start or state.index.max() < required_end:
        raise TrainingContractError(
            f"resume market cache 时间覆盖不足：required={required_start.date()}~{required_end.date()}"
        )
    _require_market_state_content(state, contract, content_end)
    return state.sort_index()


def _load_resumable_bucket_pair(
    feature_path: Path,
    state_path: Path,
    contract: FactorContract,
    *,
    bucket: Sequence[str],
    anchors: pd.DatetimeIndex,
    state_start: pd.Timestamp,
    state_required_end: pd.Timestamp,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    features = _normalise_training_cache_index(
        pd.read_parquet(feature_path),
        f"resume features[{feature_path.name}]",
    )
    state = _normalise_training_cache_index(
        pd.read_parquet(state_path),
        f"resume state[{state_path.name}]",
    )
    expected_features = [*contract.feature_names, "eligible"]
    if features.columns.tolist() != expected_features:
        raise TrainingContractError("resume feature cache schema无效")
    if state.columns.tolist() != list(_AUX_COLUMNS):
        raise TrainingContractError("resume state cache schema无效")
    feature_dates = pd.DatetimeIndex(features.index.get_level_values("date").unique())
    if len(feature_dates.difference(anchors)):
        raise TrainingContractError("resume feature cache 包含非全局锚点日期")
    feature_symbols = set(map(str, features.index.get_level_values("symbol").unique()))
    state_symbols = set(map(str, state.index.get_level_values("symbol").unique()))
    expected_symbols = set(map(str, bucket))
    if not feature_symbols.issubset(expected_symbols) or state_symbols != expected_symbols:
        raise TrainingContractError("resume bucket 股票列与冻结分桶不一致")
    state_dates = pd.DatetimeIndex(state.index.get_level_values("date").unique())
    if state_dates.empty or state_dates.min() > state_start or state_dates.max() < state_required_end:
        raise TrainingContractError("resume state cache 时间覆盖不足")
    return features, state


def _decode_object_collector(result: pd.DataFrame, columns: Sequence[str]) -> pd.DataFrame:
    stacked = result.stack(future_stack=True)
    good = stacked.map(lambda value: isinstance(value, tuple))
    stacked = stacked.loc[good]
    if stacked.empty:
        return pd.DataFrame(
            columns=list(columns),
            index=pd.MultiIndex.from_arrays([[], []], names=["date", "symbol"]),
        )
    lengths = stacked.map(len)
    if not bool((lengths == len(columns)).all()):
        raise TrainingContractError("collector payload 长度与声明列不一致")
    values = np.asarray(stacked.tolist(), dtype=np.float64)
    out = pd.DataFrame(values, index=stacked.index, columns=columns)
    out.index = out.index.set_names(["date", "symbol"])
    out.index = pd.MultiIndex.from_arrays(
        [pd.to_datetime(out.index.get_level_values(0)), out.index.get_level_values(1)],
        names=["date", "symbol"],
    )
    return out.sort_index()


def _decode_collector_frame(
    result: pd.DataFrame,
    contract: FactorContract,
) -> pd.DataFrame:
    return _decode_object_collector(
        result,
        [*contract.feature_names, *_FEATURE_AUX_COLUMNS],
    )


def _decode_state_frame(result: pd.DataFrame) -> pd.DataFrame:
    return _decode_object_collector(result, _AUX_COLUMNS)


def _eligible_feature_rows(features: pd.DataFrame) -> pd.DataFrame:
    """只保留实际进入任一 head 样本集的资格行。

    ``eligible`` 已由 ``factor.py:_eligibility_mask`` 按 PIT 口径生成。无资格
    行不会参与 Severity 或 Hazard；在 research cache 阶段剔除它们不改变
    样本，只避免把约 5,000 只历史运输域股票的 101 列特征长期常驻内存。
    """

    if "eligible" not in features.columns:
        raise TrainingContractError("feature cache 缺 eligible 列")
    return features.loc[features["eligible"].eq(1.0)].copy()


def _project_daily_market_frame(
    adapter: MatrixAdapter,
    field: str,
    columns: Sequence[str],
    dates: pd.DatetimeIndex,
) -> pd.DataFrame:
    """物理投影一个日频 market 字段，读取后再次 fail-closed 校验。"""

    requested = tuple(dict.fromkeys(str(column) for column in columns))
    if not requested:
        raise TrainingContractError(f"market field {field} 的投影列不能为空")
    if len(requested) > MAX_PROJECTED_COLUMNS:
        raise TrainingContractError(
            f"market field {field} 请求 {len(requested)} 列，超过 {MAX_PROJECTED_COLUMNS} 列上限"
        )
    frame = adapter.load_frame(
        field,
        columns=list(requested),
        warn_stale=False,
        translate_output=True,
    )
    if not isinstance(frame, pd.DataFrame):
        raise TrainingContractError(f"market field {field} 未返回 DataFrame")
    if not isinstance(frame.index, pd.MultiIndex) or frame.index.nlevels != 2:
        raise TrainingContractError(f"market field {field} 必须使用 ann_date/biz_date 双索引")
    if tuple(frame.index.names) != ("ann_date", "biz_date"):
        raise TrainingContractError(f"market field {field} 索引名必须为 ann_date/biz_date，收到 {frame.index.names}")

    actual = pd.Index([str(column) for column in frame.columns])
    if actual.has_duplicates:
        raise TrainingContractError(f"market field {field} 投影后出现重复股票列")
    if len(actual) > MAX_PROJECTED_COLUMNS:
        raise TrainingContractError(f"market field {field} 投影后仍返回 {len(actual)} 列，疑似触发全表 fallback")
    unexpected = actual.difference(pd.Index(requested))
    if len(unexpected):
        raise TrainingContractError(
            f"market field {field} 返回未请求列，疑似触发全表 fallback: {unexpected[:8].tolist()}"
        )

    projected = frame.copy()
    projected.columns = actual
    projected = _flatten_daily_frame(projected)
    projected = projected.reindex(index=dates, columns=list(requested))
    return projected.apply(pd.to_numeric, errors="coerce")


def _strict_prior_percentile(
    values: pd.Series,
    positions: np.ndarray,
    *,
    window: int = PAST_QUANTILE_WINDOW,
    min_periods: int = PAST_QUANTILE_MIN_PERIODS,
) -> np.ndarray:
    """计算仅使用 ``[T-window, T)`` 的经验分位，当前值不进入历史。"""

    raw = values.to_numpy(dtype=np.float64)
    result = np.full(len(positions), np.nan, dtype=np.float64)
    for row, position in enumerate(positions):
        current = raw[position]
        if not np.isfinite(current):
            continue
        history = raw[max(0, position - window) : position]
        history = history[np.isfinite(history)]
        if len(history) >= min_periods:
            result[row] = float(np.mean(history <= current))
    return result


def _compute_market_state(
    contract: FactorContract,
    adapter: MatrixAdapter,
    calendar: pd.DatetimeIndex,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DataFrame:
    """按股票桶聚合全市场充分统计量，避免逐日复制全市场窗口。"""

    axis = pd.DatetimeIndex(pd.to_datetime(calendar)).tz_localize(None)
    if axis.has_duplicates or not axis.is_monotonic_increasing:
        raise TrainingContractError("market state 交易日历必须唯一且单调递增")
    requested_start = _normalise_dates([start])[0]
    requested_end = _normalise_dates([end])[0]
    start_position = int(axis.get_indexer([requested_start])[0])
    end_position = int(axis.get_indexer([requested_end])[0])
    if start_position < 0 or end_position < 0:
        raise TrainingContractError("market state 起止日必须是显式交易日历中的交易日")
    if end_position < start_position:
        raise TrainingContractError("market state end 不能早于 start")
    history_start = start_position - MARKET_STATE_HISTORY
    if history_start < 0:
        raise TrainingContractError(f"market state 需要 start 之前 {MARKET_STATE_HISTORY} 个交易日的物理前史")

    calculation_dates = axis[history_start : end_position + 1]
    output_dates = axis[start_position : end_position + 1]
    output_positions = np.arange(
        MARKET_STATE_HISTORY,
        MARKET_STATE_HISTORY + len(output_dates),
        dtype=np.int64,
    )
    row_count = len(calculation_dates)
    module = contract.module

    turnover_numerator = np.zeros(row_count, dtype=np.float64)
    turnover_cap_denominator = np.zeros(row_count, dtype=np.float64)
    total_turnover = np.zeros(row_count, dtype=np.float64)
    top_turnover = np.zeros((row_count, 50), dtype=np.float64)
    margin_balance = np.zeros(row_count, dtype=np.float64)
    margin_report_cap = np.zeros(row_count, dtype=np.float64)
    margin_all_cap = np.zeros(row_count, dtype=np.float64)
    margin_report_count = np.zeros(row_count, dtype=np.float64)
    universe_count = np.zeros(row_count, dtype=np.float64)
    market_return_numerator = np.zeros(row_count, dtype=np.float64)
    market_return_denominator = np.zeros(row_count, dtype=np.float64)

    gate1000 = np.asarray(calculation_dates >= pd.Timestamp("2014-10-17"))[:, None]
    gate2000 = np.asarray(calculation_dates >= pd.Timestamp("2023-08-11"))[:, None]
    for bucket in _symbol_buckets(adapter, contract):
        membership800 = _project_daily_market_frame(adapter, module.F_CSI800, bucket, calculation_dates).to_numpy(
            dtype=np.float64
        )
        membership1000 = _project_daily_market_frame(adapter, module.F_CSI1000, bucket, calculation_dates).to_numpy(
            dtype=np.float64
        )
        membership2000 = _project_daily_market_frame(adapter, module.F_CSI2000, bucket, calculation_dates).to_numpy(
            dtype=np.float64
        )
        pool = (membership800 == 1.0) | ((membership1000 == 1.0) & gate1000) | ((membership2000 == 1.0) & gate2000)
        universe_count += pool.sum(axis=1, dtype=np.float64)

        close = _project_daily_market_frame(adapter, module.F_CLOSE, bucket, calculation_dates).to_numpy(
            dtype=np.float64
        )
        circulation = _project_daily_market_frame(adapter, module.F_CIRCULATION_A, bucket, calculation_dates).to_numpy(
            dtype=np.float64
        )
        float_cap = close * circulation
        turnover = _project_daily_market_frame(adapter, module.F_TURNOVER_VALUE, bucket, calculation_dates).to_numpy(
            dtype=np.float64
        )

        matched_turnover = pool & np.isfinite(turnover) & (turnover > 0.0) & np.isfinite(float_cap) & (float_cap > 0.0)
        turnover_numerator += np.where(matched_turnover, turnover, 0.0).sum(axis=1)
        turnover_cap_denominator += np.where(matched_turnover, float_cap, 0.0).sum(axis=1)

        valid_turnover = pool & np.isfinite(turnover) & (turnover > 0.0)
        bucket_turnover = np.where(valid_turnover, turnover, 0.0)
        total_turnover += bucket_turnover.sum(axis=1)
        combined = np.concatenate((top_turnover, bucket_turnover), axis=1)
        top_turnover = np.partition(
            combined,
            combined.shape[1] - top_turnover.shape[1],
            axis=1,
        )[:, -top_turnover.shape[1] :]

        margin = _project_daily_market_frame(adapter, module.F_MARGIN, bucket, calculation_dates).to_numpy(
            dtype=np.float64
        )
        cap_valid = pool & np.isfinite(float_cap) & (float_cap > 0.0)
        report_valid = cap_valid & np.isfinite(margin)
        margin_balance += np.where(report_valid, margin, 0.0).sum(axis=1)
        margin_report_cap += np.where(report_valid, float_cap, 0.0).sum(axis=1)
        margin_all_cap += np.where(cap_valid, float_cap, 0.0).sum(axis=1)
        margin_report_count += report_valid.sum(axis=1, dtype=np.float64)

        adjustment = _project_daily_market_frame(adapter, module.F_ADJ, bucket, calculation_dates).to_numpy(
            dtype=np.float64
        )
        adjusted_close = close * adjustment
        stock_return = np.full_like(adjusted_close, np.nan, dtype=np.float64)
        with np.errstate(divide="ignore", invalid="ignore"):
            stock_return[1:] = adjusted_close[1:] / adjusted_close[:-1] - 1.0
        previous_cap = np.full_like(float_cap, np.nan, dtype=np.float64)
        previous_cap[1:] = float_cap[:-1]
        valid_return = pool & np.isfinite(stock_return) & np.isfinite(previous_cap) & (previous_cap > 0.0)
        weighted_return = np.zeros_like(stock_return, dtype=np.float64)
        np.multiply(stock_return, previous_cap, out=weighted_return, where=valid_return)
        market_return_numerator += weighted_return.sum(axis=1)
        market_return_denominator += np.where(valid_return, previous_cap, 0.0).sum(axis=1)

    daily_turnover = np.divide(
        turnover_numerator,
        turnover_cap_denominator,
        out=np.full(row_count, np.nan, dtype=np.float64),
        where=turnover_cap_denominator > 0.0,
    )
    turnover_5d = pd.Series(daily_turnover, index=calculation_dates).rolling(5, min_periods=5).mean()
    turnover_crowding = _strict_prior_percentile(turnover_5d, output_positions)
    topn_concentration = np.divide(
        top_turnover.sum(axis=1),
        total_turnover,
        out=np.full(row_count, np.nan, dtype=np.float64),
        where=total_turnover > 0.0,
    )
    margin_intensity = np.divide(
        margin_balance,
        margin_report_cap,
        out=np.full(row_count, np.nan, dtype=np.float64),
        where=margin_report_cap > 0.0,
    )
    margin_coverage = np.divide(
        margin_report_cap,
        margin_all_cap,
        out=np.full(row_count, np.nan, dtype=np.float64),
        where=margin_all_cap > 0.0,
    )
    market_return = np.divide(
        market_return_numerator,
        market_return_denominator,
        out=np.full(row_count, np.nan, dtype=np.float64),
        where=market_return_denominator > 0.0,
    )

    style_names = tuple(str(value) for value in module.STYLE_NAMES)
    state_columns = _market_state_columns(contract)
    if len(style_names) != 10 or len(state_columns) != 32:
        raise TrainingContractError("market state 合同必须是十维风格与固定 32 列")
    style = _project_daily_market_frame(
        adapter,
        module.F_STYLE_RETURN,
        style_names,
        calculation_dates,
    )
    state_values = np.full((len(output_dates), len(state_columns)), np.nan, dtype=np.float64)
    for row, position in enumerate(output_positions):
        wind = module._wind_state(style.iloc[position - 85 : position + 1])
        state_values[row, :10] = pd.Series(wind["style_innovation"], index=style_names, dtype=float).to_numpy(
            dtype=np.float64
        )
        state_values[row, 10:20] = pd.Series(wind["style_direction"], index=style_names, dtype=float).to_numpy(
            dtype=np.float64
        )
        state_values[row, 20:25] = [
            float(wind["wind_speed"]),
            float(wind["wind_rotation"]),
            float(wind["wind_acceleration"]),
            float(wind["style_sync_lmax"]),
            float(wind["style_sync_mean_abs_corr"]),
        ]

    state_values[:, 25] = margin_intensity[output_positions]
    state_values[:, 26] = margin_report_count[output_positions]
    state_values[:, 27] = margin_coverage[output_positions]
    state_values[:, 28] = topn_concentration[output_positions]
    state_values[:, 29] = turnover_crowding
    state_values[:, 30] = universe_count[output_positions]
    state_values[:, 31] = market_return[output_positions]
    return pd.DataFrame(
        state_values,
        index=pd.DatetimeIndex(output_dates, name="date"),
        columns=list(state_columns),
    )


def _require_market_state_content(
    state: pd.DataFrame,
    contract: FactorContract,
    required_end: pd.Timestamp,
) -> None:
    """确认关键截止日有真实市场内容，而不只是 reindex 生成的空行。"""

    required_date = _normalise_dates([required_end])[0]
    if required_date not in state.index:
        raise TrainingContractError(f"market state 依赖水位不足：required_end={required_date.date()} 不在结果索引")
    row = state.loc[required_date]
    if not isinstance(row, pd.Series):
        raise TrainingContractError("market state required_end 索引必须唯一")

    style_names = tuple(str(value) for value in contract.module.STYLE_NAMES)
    required_finite = [
        *(f"style_innovation__{name}" for name in style_names),
        "style_sync_lmax",
        "style_sync_mean_abs_corr",
        "topn_turnover_concentration",
        "market_return",
    ]
    missing = [name for name in required_finite if not np.isfinite(float(row[name]))]
    member_count = float(row["universe_member_count"])
    problems: list[str] = []
    if not np.isfinite(member_count) or member_count <= 0.0:
        problems.append(f"universe_member_count={member_count!r}")
    if missing:
        problems.append(f"non_finite={missing}")
    if problems:
        raise TrainingContractError(
            f"market state 依赖水位不足：required_end={required_date.date()}；" + "；".join(problems)
        )


def _build_market_state(
    contract: FactorContract,
    adapter: MatrixAdapter,
    calendar: pd.DatetimeIndex,
    start: pd.Timestamp,
    end: pd.Timestamp,
    required_end: pd.Timestamp,
    writer: CacheWriter,
    *,
    overwrite: bool,
) -> tuple[pd.DataFrame, Path]:
    state = _compute_market_state(contract, adapter, calendar, start, end)
    if state.empty:
        raise TrainingContractError("market collector 未生成任何逐日状态")
    available_start = pd.Timestamp(state.index.min())
    available_end = pd.Timestamp(state.index.max())
    if available_start > start:
        raise TrainingContractError(
            f"market state 前史不足：要求从 {start.date()} 开始，实际从 {available_start.date()} 开始"
        )
    if available_end < required_end:
        raise TrainingContractError(
            f"market state 无法覆盖特征截止日：要求至少到 {required_end.date()}，实际到 {available_end.date()}"
        )
    _require_market_state_content(state, contract, required_end)
    token = _cache_token("market", start, end, 0)
    target = writer.root / f"{token}.parquet"
    if target.exists() and not overwrite:
        raise FileExistsError(f"拒绝覆盖已有 market state cache: {target}")
    return state, writer.write_indicator(token, state)


def _execute_upstreams(
    contract: FactorContract,
    loader: ProjectedLoader,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    seeded_upstreams: Mapping[str, pd.DataFrame] | None = None,
) -> dict[str, pd.DataFrame]:
    """执行递归闭包；调用方可预置已按同一 PIT 口径计算的内部上游。"""

    all_classes = {
        cls.factor_code: cls
        for cls in load_factor_classes(_factor_path())
        if cls.factor_code not in {"PRICE_TURBULENCE_HAZARD", "PRICE_TURBULENCE_SEVERITY"}
        and cls.factor_code != "__PT_TRAINING_COLLECTOR__"
    }
    required: set[str] = set()
    output = dict(seeded_upstreams or {})
    invalid_seeds = [code for code, frame in output.items() if not isinstance(frame, pd.DataFrame)]
    if invalid_seeds:
        raise TrainingContractError(f"seeded upstream 必须是 DataFrame: {invalid_seeds}")

    def visit(code: str) -> None:
        if code in output or code in required or code not in all_classes:
            return
        required.add(code)
        for dependency in all_classes[code].definition().dependencies:
            visit(dependency.field)

    for dependency in contract.dependencies:
        visit(dependency.field)
    for factor_code in contract.terminal_factor_codes:
        visit(factor_code)
    classes = [cls for code, cls in all_classes.items() if code in required and code not in output]
    class_codes = set(all_classes)
    pending = list(classes)
    while pending:
        progressed = False
        for cls in tuple(pending):
            internal = {dep.field for dep in cls.definition().dependencies if dep.field in class_codes}
            if not internal.issubset(output):
                continue
            class_preserve = {
                dependency.field for dependency in cls.definition().dependencies if dependency.preserve_columns
            }
            child_loader = ProjectedLoader(
                loader.adapter,
                loader.bucket,
                class_preserve,
                upstreams={**loader.upstreams, **output},
                shared_preserved=loader.shared_preserved,
                sparse_fields=loader.sparse_fields,
                calendar=loader.calendar,
            )
            output[cls.factor_code] = execute_factor(
                cls,
                ids=loader.bucket,
                start=str(start.date()),
                end=str(end.date()),
                data_loader=child_loader,
            )
            pending.remove(cls)
            progressed = True
        if not progressed:
            unresolved = {
                cls.factor_code: [
                    dep.field
                    for dep in cls.definition().dependencies
                    if dep.field in class_codes and dep.field not in output
                ]
                for cls in pending
            }
            raise TrainingContractError(f"factor 内部上游存在环或缺失: {unresolved}")
    return output


def _execute_training_residual(
    contract: FactorContract,
    loader: ProjectedLoader,
    market_state: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DataFrame:
    """按股票桶逐 bar 生成残差，市场收益只消费已构建的 market state。"""

    collector = make_training_residual_collector(contract)
    preserve = {dependency.field for dependency in collector.definition().dependencies if dependency.preserve_columns}
    residual_loader = ProjectedLoader(
        loader.adapter,
        loader.bucket,
        preserve,
        upstreams={**loader.upstreams, MARKET_STATE_FIELD: market_state},
        shared_preserved=loader.shared_preserved,
        sparse_fields=loader.sparse_fields,
        calendar=loader.calendar,
    )
    return execute_factor(
        collector,
        ids=loader.bucket,
        start=str(start.date()),
        end=str(end.date()),
        data_loader=residual_loader,
    )


def build_upstreams(start: str, end: str, *, overwrite: bool = False) -> list[Path]:
    contract = load_factor_contract()
    adapter = MatrixAdapter(code_style="wind")
    begin, finish = pd.Timestamp(start), pd.Timestamp(end)
    buckets = _symbol_buckets(adapter, contract)
    preserve = _preserve_fields(contract)
    shared: dict[str, pd.DataFrame] = {}
    writer = _cache_writer()
    written: list[Path] = []
    for bucket_no, bucket in enumerate(buckets):
        loader = ProjectedLoader(adapter, bucket, preserve, shared_preserved=shared)
        upstreams = _execute_upstreams(contract, loader, begin, finish)
        for code, frame in upstreams.items():
            token = _cache_token(f"upstream_{code.lower()}", begin, finish, bucket_no)
            target = writer.root / f"{token}.parquet"
            if target.exists() and not overwrite:
                raise FileExistsError(f"拒绝覆盖已有 upstream cache: {target}")
            written.append(writer.write_indicator(token, frame))
    writer.finalize(
        lineage={"data_sources": sorted({dep.field for dep in contract.dependencies})},
        version=f"spec-{SPEC_VERSION}",
        code_hash=contract.code_hash,
        extra={"feature_schema_hash": contract.feature_schema_hash, "kind": "upstreams"},
    )
    return written


def build_features(
    start: str,
    end: str,
    *,
    overwrite: bool = False,
    resume: bool = False,
    workers: int = 1,
) -> list[Path]:
    if overwrite and resume:
        raise ValueError("overwrite 与 resume 互斥")
    if workers < 1:
        raise ValueError("workers 必须为正整数")
    contract = load_factor_contract()
    adapter = MatrixAdapter(code_style="wind")
    calendar = _calendar(adapter, contract)
    begin, feature_end = pd.Timestamp(start), pd.Timestamp(end)
    begin_pos = int(calendar.searchsorted(begin, side="left"))
    if begin_pos >= len(calendar):
        raise ValueError("start 晚于交易日历末端")
    state_start_pos = begin_pos - PAST_QUANTILE_WINDOW
    if state_start_pos < 0:
        raise TrainingContractError(
            f"build-features 需要 start 之前至少 {PAST_QUANTILE_WINDOW} 个交易日生成严格 prior Qhist"
        )
    state_start = calendar[state_start_pos]
    state_collector = make_state_collector(contract)
    calendar_windows = [
        dependency.window
        for dependency in state_collector.definition().dependencies
        if dependency.field == contract.module.F_CALENDAR
    ]
    if len(calendar_windows) != 1:
        raise TrainingContractError("state collector 必须且只能声明一个交易日历依赖")
    upstream_history = max(PAST_WINDOW, int(calendar_windows[0]))
    upstream_start_pos = state_start_pos - (upstream_history - 1)
    if upstream_start_pos < 0:
        raise TrainingContractError(
            f"build-features 还需要 state_start 之前 {upstream_history - 1} 个交易日生成完整 Vpast 与上市资格窗口"
        )
    upstream_start = calendar[upstream_start_pos]
    end_pos = int(calendar.searchsorted(feature_end, side="right")) - 1
    if end_pos < 0:
        raise ValueError("end 早于交易日历起点")
    exec_end_pos = min(end_pos + LABEL_HORIZON, len(calendar) - 1)
    exec_end = calendar[exec_end_pos]
    anchors = global_anchor_dates(calendar)
    anchors = anchors[(anchors >= begin) & (anchors <= feature_end)]
    buckets = _symbol_buckets(adapter, contract)
    preserve = _preserve_fields(contract)
    collector = make_training_collector(contract, anchors)
    writer = _cache_writer()
    market_token = _cache_token("market", upstream_start, exec_end, 0)
    market_path = writer.root / f"{market_token}.parquet"
    bucket_paths = [
        (
            writer.root / f"{_cache_token('features', begin, feature_end, bucket_no)}.parquet",
            writer.root / f"{_cache_token('state', begin, feature_end, bucket_no)}.parquet",
        )
        for bucket_no in range(len(buckets))
    ]
    build_contract = {
        "version": 1,
        "spec_version": SPEC_VERSION,
        "spec_sha256": contract.spec_hash,
        "factor_source_sha256": contract.code_hash,
        "training_source_sha256": _sha256_file(Path(__file__).resolve()),
        "feature_schema_sha256": contract.feature_schema_hash,
        "feature_schema": list(contract.feature_names),
        "feature_start": str(begin.date()),
        "feature_end": str(feature_end.date()),
        "state_start": str(state_start.date()),
        "upstream_start": str(upstream_start.date()),
        "label_tail_end": str(exec_end.date()),
        "bucket_count": len(buckets),
        "bucket_sha256": _sha256_bytes(_canonical_json_bytes(buckets)),
        "global_stride": GLOBAL_STRIDE,
        "past_quantile_window": PAST_QUANTILE_WINDOW,
        "label_horizon": LABEL_HORIZON,
        "matrix_root": str(adapter.matrix_root.resolve()),
        "input_matrix_watermarks": _input_watermarks(contract, adapter),
    }
    contract_path = _ensure_resumable_build_contract(
        writer,
        _build_contract_token(begin, feature_end),
        build_contract,
        overwrite=overwrite,
        resume=resume,
        related_paths=[market_path, *(path for pair in bucket_paths for path in pair)],
    )
    written: list[Path] = [contract_path]
    market_state: pd.DataFrame | None = None
    if resume and market_path.exists():
        try:
            market_state = _load_resumable_market_state(
                market_path,
                contract,
                required_start=upstream_start,
                required_end=exec_end,
                content_end=calendar[end_pos],
            )
            print(f"resume: reuse {market_path.name}", flush=True)
        except Exception as error:  # noqa: BLE001 - 损坏/半写 cache 统一重算
            print(f"resume: rebuild invalid {market_path.name}: {error}", flush=True)
    if market_state is None:
        market_state, market_path = _build_market_state(
            contract,
            adapter,
            calendar,
            upstream_start,
            exec_end,
            calendar[end_pos],
            writer,
            overwrite=overwrite or resume,
        )
    written.append(market_path)
    state_tail_ends = [pd.Timestamp(market_state.index.max())]
    stock_preserve = {
        dependency.field
        for dependency in (
            *collector.definition().dependencies,
            *state_collector.definition().dependencies,
        )
        if dependency.preserve_columns
    }
    sparse_fields = {dependency.field for dependency in contract.dependencies if dependency.sparse_ffill}
    training_history_fields = _ordinary_history_boundary_fields(collector)

    def build_bucket(task: tuple[int, list[str]]) -> tuple[list[Path], pd.Timestamp]:
        bucket_no, bucket = task
        feature_path, state_path = bucket_paths[bucket_no]
        if resume and (feature_path.exists() or state_path.exists()):
            if feature_path.exists() and state_path.exists():
                try:
                    resumed_features, resumed_state = _load_resumable_bucket_pair(
                        feature_path,
                        state_path,
                        contract,
                        bucket=bucket,
                        anchors=anchors,
                        state_start=state_start,
                        state_required_end=calendar[end_pos],
                    )
                    resumed_dates = pd.DatetimeIndex(resumed_state.index.get_level_values("date").unique())
                    print(f"resume: reuse bucket {bucket_no:03d}", flush=True)
                    del resumed_features, resumed_state
                    return [feature_path, state_path], pd.Timestamp(resumed_dates.max())
                except Exception as error:  # noqa: BLE001 - 损坏/半写 pair 统一重算
                    print(f"resume: rebuild invalid bucket {bucket_no:03d}: {error}", flush=True)
            else:
                print(f"resume: rebuild incomplete bucket {bucket_no:03d}", flush=True)

        local_adapter = MatrixAdapter(code_style="wind")
        upstream_shared: dict[str, pd.DataFrame] = {}
        loader = ProjectedLoader(
            local_adapter,
            bucket,
            preserve,
            shared_preserved=upstream_shared,
            calendar=calendar,
        )
        training_residual = _execute_training_residual(
            contract,
            loader,
            market_state,
            state_start,
            exec_end,
        )
        upstreams = _execute_upstreams(
            contract,
            loader,
            upstream_start,
            exec_end,
            seeded_upstreams={contract.module.F_RESIDUAL: training_residual},
        )
        collector_shared: dict[str, pd.DataFrame] = {}
        collector_loader = ProjectedLoader(
            local_adapter,
            bucket,
            stock_preserve,
            upstreams={**upstreams, MARKET_STATE_FIELD: market_state},
            shared_preserved=collector_shared,
            sparse_fields=sparse_fields,
            calendar=calendar,
            nan_history_start_fields=training_history_fields,
            history_start=state_start,
        )
        state_result = execute_factor(
            state_collector,
            ids=bucket,
            start=str(state_start.date()),
            end=str(exec_end.date()),
            data_loader=collector_loader,
        )
        result = execute_factor(
            collector,
            ids=bucket,
            start=str(state_start.date()),
            end=str(exec_end.date()),
            data_loader=collector_loader,
        )
        result = result.loc[pd.DatetimeIndex(result.index).isin(anchors)]
        long = _decode_collector_frame(result, contract)
        features = long.loc[:, [*contract.feature_names, "eligible"]]
        state = _decode_state_frame(state_result)
        if state.empty:
            raise TrainingContractError(f"bucket {bucket_no} 未生成任何逐日 state")
        state_dates = pd.DatetimeIndex(state.index.get_level_values("date").unique())
        if state_dates.min() > state_start:
            raise TrainingContractError(
                f"bucket {bucket_no} state 前史不足：要求从 {state_start.date()} 开始，"
                f"实际从 {state_dates.min().date()} 开始"
            )
        if state_dates.max() < calendar[end_pos]:
            raise TrainingContractError(
                f"bucket {bucket_no} state 无法覆盖特征截止日："
                f"要求至少到 {calendar[end_pos].date()}，实际到 {state_dates.max().date()}"
            )
        observed_feature_dates = pd.DatetimeIndex(features.index.get_level_values("date").unique())
        missing_feature_dates = anchors.difference(observed_feature_dates)
        if len(missing_feature_dates):
            raise TrainingContractError(
                f"bucket {bucket_no} feature cache 缺 {len(missing_feature_dates)} 个全局锚点；"
                f"首个缺口={missing_feature_dates[0].date()}"
            )
        features = _eligible_feature_rows(features)
        bucket_written: list[Path] = []
        for prefix, frame in (("features", features), ("state", state)):
            token = _cache_token(prefix, begin, feature_end, bucket_no)
            target = writer.root / f"{token}.parquet"
            if target.exists() and not (overwrite or resume):
                raise FileExistsError(f"拒绝覆盖已有 feature cache: {target}")
            bucket_written.append(writer.write_indicator(token, frame))
        print(f"build-features: completed bucket {bucket_no:03d}/{len(buckets) - 1:03d}", flush=True)
        return bucket_written, pd.Timestamp(state_dates.max())

    tasks = list(enumerate(buckets))
    if workers == 1 or len(tasks) == 1:
        bucket_results = [build_bucket(task) for task in tasks]
    else:
        with ThreadPoolExecutor(max_workers=min(workers, len(tasks))) as pool:
            bucket_results = list(pool.map(build_bucket, tasks))
    for bucket_written, state_tail_end in bucket_results:
        written.extend(bucket_written)
        state_tail_ends.append(state_tail_end)
    writer.finalize(
        lineage={"data_sources": sorted({dep.field for dep in contract.dependencies})},
        version=f"spec-{SPEC_VERSION}",
        code_hash=contract.code_hash,
        extra={
            "feature_schema_hash": contract.feature_schema_hash,
            "feature_start": str(begin.date()),
            "feature_end": str(feature_end.date()),
            "state_start": str(state_start.date()),
            "upstream_start": str(upstream_start.date()),
            "requested_label_tail_end": str(exec_end.date()),
            "actual_label_tail_end": str(min(state_tail_ends).date()),
            "label_tail_end": str(min(state_tail_ends).date()),
            "label_tail_complete": min(state_tail_ends) >= exec_end,
            "build_workers": workers,
        },
    )
    return written


@dataclass(frozen=True)
class RobustPreprocessor:
    names: tuple[str, ...]
    indicator_mask: np.ndarray
    median: np.ndarray
    scale: np.ndarray
    constant_mask: np.ndarray
    std_fallback_mask: np.ndarray

    @classmethod
    def fit(
        cls,
        values: np.ndarray,
        names: Sequence[str],
        indicator_mask: np.ndarray,
    ) -> RobustPreprocessor:
        x = np.asarray(values, dtype=np.float64)
        indicators = np.asarray(indicator_mask, dtype=bool)
        if x.ndim != 2 or x.shape[1] != len(names) or len(indicators) != x.shape[1]:
            raise ValueError("preprocessor 输入 shape 与 schema 不一致")
        median = np.zeros(x.shape[1], dtype=np.float64)
        scale = np.ones(x.shape[1], dtype=np.float64)
        constant = np.zeros(x.shape[1], dtype=bool)
        std_fallback = np.zeros(x.shape[1], dtype=bool)
        for column in range(x.shape[1]):
            observed = x[np.isfinite(x[:, column]), column]
            if indicators[column]:
                if len(observed) != len(x) or not np.isin(observed, (0.0, 1.0)).all():
                    raise ValueError(f"missing indicator {names[column]!r} 必须完整且仅为 0/1")
                continue
            if not len(observed):
                constant[column] = True
                continue
            med = float(np.median(observed))
            median[column] = med
            if np.all(observed == observed[0]):
                constant[column] = True
                scale[column] = 0.0
                continue
            mad = float(np.median(np.abs(observed - med)))
            if not np.isfinite(mad):
                raise ValueError(f"连续特征 {names[column]!r} 的 MAD 非有限")
            if mad > 0.0:
                scale[column] = MAD_NORMALIZATION * mad
                continue
            fallback_scale = float(np.std(observed, ddof=0))
            if not np.isfinite(fallback_scale) or fallback_scale <= 0.0:
                raise ValueError(f"非常数连续特征 {names[column]!r} 的 MAD=0，但总体标准差回退值无效")
            scale[column] = fallback_scale
            std_fallback[column] = True
        if np.any(constant & std_fallback):
            raise AssertionError("constant_mask 与 std_fallback_mask 不得重叠")
        return cls(tuple(names), indicators, median, scale, constant, std_fallback)

    def transform(self, values: np.ndarray) -> np.ndarray:
        x = np.asarray(values, dtype=np.float64).copy()
        if x.ndim != 2 or x.shape[1] != len(self.names):
            raise ValueError("transform 输入 shape 与 fitted schema 不一致")
        for column in range(x.shape[1]):
            if self.indicator_mask[column]:
                if not np.isfinite(x[:, column]).all() or not np.isin(x[:, column], (0.0, 1.0)).all():
                    raise ValueError(f"missing indicator {self.names[column]!r} 非完整 0/1")
                continue
            missing = ~np.isfinite(x[:, column])
            x[missing, column] = self.median[column]
            if self.constant_mask[column]:
                x[:, column] = 0.0
            else:
                if not np.isfinite(self.scale[column]) or self.scale[column] <= 0.0:
                    raise ValueError(f"连续特征 {self.names[column]!r} 的缩放尺度无效")
                x[:, column] = np.clip(
                    (x[:, column] - self.median[column]) / self.scale[column],
                    -8.0,
                    8.0,
                )
        return x


@dataclass(frozen=True)
class HeadFit:
    name: str
    preprocessor: RobustPreprocessor
    coefficients: np.ndarray
    intercepts: np.ndarray
    selected_hyperparameters: tuple[float, ...]
    validation_scores: tuple[float, ...]
    sample_count: int
    date_count: int


def _weighted_mean_squared_error(y_true: np.ndarray, y_pred: np.ndarray, weight: np.ndarray) -> float:
    return float(np.average(np.square(y_true - y_pred), weights=weight))


def _weighted_brier(y_true: np.ndarray, probability: np.ndarray, weight: np.ndarray) -> float:
    return float(np.average(np.square(y_true - probability), weights=weight))


def _fit_logistic_checked(
    model: LogisticRegression,
    x: np.ndarray,
    y: np.ndarray,
    sample_weight: np.ndarray,
    *,
    error_context: str,
) -> None:
    """拟合并用模型自身状态执行线程安全的 fail-closed 收敛检查。"""

    model.fit(x, y, sample_weight=sample_weight)
    n_iter = np.asarray(model.n_iter_, dtype=np.int64).reshape(-1)
    max_iter = int(model.get_params(deep=False)["max_iter"])
    if n_iter.size == 0 or np.any(n_iter >= max_iter):
        observed = ",".join(map(str, n_iter.tolist())) or "missing"
        raise RuntimeError(f"{error_context}; n_iter={observed}, max_iter={max_iter}")


def _fit_severity_head(
    x_subtrain: np.ndarray,
    y_subtrain: np.ndarray,
    dates_subtrain: Sequence[Any],
    x_validation: np.ndarray,
    y_validation: np.ndarray,
    dates_validation: Sequence[Any],
    x_all: np.ndarray,
    y_all: np.ndarray,
    dates_all: Sequence[Any],
    names: Sequence[str],
    indicator_mask: np.ndarray,
) -> HeadFit:
    pre = RobustPreprocessor.fit(x_subtrain, names, indicator_mask)
    x_train_z = pre.transform(x_subtrain)
    x_validation_z = pre.transform(x_validation)
    train_weight = equal_date_weights(dates_subtrain)
    validation_weight = equal_date_weights(dates_validation)
    chosen: list[float] = []
    scores: list[float] = []
    for count in STAGE_FEATURE_COUNTS:
        candidates: list[tuple[float, float]] = []
        for alpha in RIDGE_ALPHAS:
            model = Ridge(alpha=alpha, fit_intercept=True, solver="cholesky")
            model.fit(x_train_z[:, :count], y_subtrain, sample_weight=train_weight)
            pred = model.predict(x_validation_z[:, :count])
            candidates.append((_weighted_mean_squared_error(y_validation, pred, validation_weight), alpha))
        score, alpha = min(candidates, key=lambda item: (item[0], -item[1]))
        scores.append(score)
        chosen.append(alpha)

    del candidates, model, pred, pre, train_weight, validation_weight
    del x_train_z, x_validation_z
    final_pre = RobustPreprocessor.fit(x_all, names, indicator_mask)
    x_all_z = final_pre.transform(x_all)
    all_weight = equal_date_weights(dates_all)
    coefs = np.zeros((len(STAGE_FEATURE_COUNTS), len(names)), dtype=np.float64)
    intercepts = np.zeros(len(STAGE_FEATURE_COUNTS), dtype=np.float64)
    for stage, (count, alpha) in enumerate(zip(STAGE_FEATURE_COUNTS, chosen, strict=True)):
        model = Ridge(alpha=alpha, fit_intercept=True, solver="cholesky")
        model.fit(x_all_z[:, :count], y_all, sample_weight=all_weight)
        coefs[stage, :count] = model.coef_
        intercepts[stage] = float(model.intercept_)
    return HeadFit(
        "severity",
        final_pre,
        coefs,
        intercepts,
        tuple(chosen),
        tuple(scores),
        len(y_all),
        len(pd.unique(pd.to_datetime(dates_all))),
    )


def _fit_hazard_head(
    x_subtrain: np.ndarray,
    y_subtrain: np.ndarray,
    dates_subtrain: Sequence[Any],
    x_validation: np.ndarray,
    y_validation: np.ndarray,
    dates_validation: Sequence[Any],
    x_all: np.ndarray,
    y_all: np.ndarray,
    dates_all: Sequence[Any],
    names: Sequence[str],
    indicator_mask: np.ndarray,
) -> HeadFit:
    if len(np.unique(y_subtrain)) != 2 or len(np.unique(y_validation)) != 2 or len(np.unique(y_all)) != 2:
        raise ValueError("Hazard 子训练、验证和最终 refit 样本都必须包含两类")
    pre = RobustPreprocessor.fit(x_subtrain, names, indicator_mask)
    x_train_z = pre.transform(x_subtrain)
    x_validation_z = pre.transform(x_validation)
    train_weight = equal_date_weights(dates_subtrain)
    validation_weight = equal_date_weights(dates_validation)
    chosen: list[float] = []
    scores: list[float] = []
    for count in STAGE_FEATURE_COUNTS:
        candidates: list[tuple[float, float]] = []
        model = LogisticRegression(
            C=LOGISTIC_CS[0],
            class_weight=None,
            fit_intercept=True,
            solver="lbfgs",
            max_iter=LOGISTIC_MAX_ITER,
            tol=1e-10,
            warm_start=True,
        )
        for c_value in LOGISTIC_CS:
            model.set_params(C=c_value)
            _fit_logistic_checked(
                model,
                x_train_z[:, :count],
                y_subtrain,
                train_weight,
                error_context=f"Hazard Logistic 未收敛: stage={count}, C={c_value}",
            )
            probability = model.predict_proba(x_validation_z[:, :count])[:, 1]
            candidates.append((_weighted_brier(y_validation, probability, validation_weight), c_value))
        score, c_value = min(candidates, key=lambda item: (item[0], item[1]))
        scores.append(score)
        chosen.append(c_value)

    del candidates, model, probability, pre, train_weight, validation_weight
    del x_train_z, x_validation_z
    final_pre = RobustPreprocessor.fit(x_all, names, indicator_mask)
    x_all_z = final_pre.transform(x_all)
    all_weight = equal_date_weights(dates_all)
    coefs = np.zeros((len(STAGE_FEATURE_COUNTS), len(names)), dtype=np.float64)
    intercepts = np.zeros(len(STAGE_FEATURE_COUNTS), dtype=np.float64)
    for stage, (count, c_value) in enumerate(zip(STAGE_FEATURE_COUNTS, chosen, strict=True)):
        model = LogisticRegression(
            C=c_value,
            class_weight=None,
            fit_intercept=True,
            solver="lbfgs",
            max_iter=LOGISTIC_MAX_ITER,
            tol=1e-10,
        )
        _fit_logistic_checked(
            model,
            x_all_z[:, :count],
            y_all,
            all_weight,
            error_context=f"Hazard Logistic 最终 refit 未收敛: stage={count}, C={c_value}",
        )
        coefs[stage, :count] = model.coef_[0]
        intercepts[stage] = float(model.intercept_[0])
    return HeadFit(
        "hazard",
        final_pre,
        coefs,
        intercepts,
        tuple(chosen),
        tuple(scores),
        len(y_all),
        len(pd.unique(pd.to_datetime(dates_all))),
    )


def _rolling_prior_quantile(
    values: pd.Series,
    quantile: float,
    *,
    window: int = PAST_QUANTILE_WINDOW,
    min_periods: int = PAST_QUANTILE_MIN_PERIODS,
) -> pd.Series:
    return values.groupby(level="symbol", sort=False).transform(
        lambda series: (
            series.shift(1).rolling(window, min_periods=min_periods).quantile(quantile, interpolation="linear")
        )
    )


def _forward_labels(
    state: pd.DataFrame,
    calendar: pd.DatetimeIndex,
    *,
    anchor_dates: pd.DatetimeIndex | None = None,
) -> pd.DataFrame:
    """从逐日 q/logPe 生成未来20日标签；输入必须是完整逐日状态。"""

    required = {"q", "log_q", "log_pe", "past_turbulence", "eligible"}
    if not required.issubset(state.columns):
        raise TrainingContractError(f"state cache 缺列: {sorted(required - set(state.columns))}")
    if state.empty:
        raise TrainingContractError("state cache 为空")
    state_dates = pd.DatetimeIndex(state.index.get_level_values("date"))
    calendar = _normalise_dates(calendar)
    calendar = calendar[(calendar >= state_dates.min()) & (calendar <= state_dates.max())]
    if calendar.empty:
        raise TrainingContractError("state cache 与显式交易日历没有交集")
    anchors = None if anchor_dates is None else set(_normalise_dates(anchor_dates))
    pieces: list[pd.DataFrame] = []
    for symbol, group in state.groupby(level="symbol", sort=False):
        daily = group.droplevel("symbol").reindex(calendar)
        q = daily["q"].to_numpy(dtype=np.float64)
        log_q = daily["log_q"].to_numpy(dtype=np.float64)
        log_pe = daily["log_pe"].to_numpy(dtype=np.float64)
        n = len(daily)
        y_level = np.full(n, np.nan)
        y_log = np.full(n, np.nan)
        y_rv = np.full(n, np.nan)
        y_trend = np.full(n, np.nan)
        y_rough = np.full(n, np.nan)
        y_anchor = np.full(n, np.nan)
        if n > LABEL_HORIZON:
            q_future = np.lib.stride_tricks.sliding_window_view(q, LABEL_HORIZON)[1:]
            log_q_future = np.lib.stride_tricks.sliding_window_view(log_q, LABEL_HORIZON)[1:]
            log_pe_future = np.lib.stride_tricks.sliding_window_view(log_pe, LABEL_HORIZON)[1:]
            log_q_path = np.lib.stride_tricks.sliding_window_view(log_q, LABEL_HORIZON + 1)
            anchor_count = n - LABEL_HORIZON
            valid_q = np.isfinite(q_future).all(axis=1)
            valid_log_q = np.isfinite(log_q_future).all(axis=1)
            valid_log_pe = np.isfinite(log_pe_future).all(axis=1)
            valid_path = np.isfinite(log_q_path).all(axis=1)
            y_level[:anchor_count] = np.where(valid_q, np.std(q_future, axis=1, ddof=0), np.nan)
            y_log[:anchor_count] = np.where(valid_log_q, np.std(log_q_future, axis=1, ddof=0), np.nan)
            increments = np.diff(log_q_path, axis=1)
            rv = np.sqrt(np.square(increments).sum(axis=1))
            trend = np.abs(log_q_path[:, -1] - log_q_path[:, 0])
            y_rv[:anchor_count] = np.where(valid_path, rv, np.nan)
            y_trend[:anchor_count] = np.where(valid_path, trend, np.nan)
            y_rough[:anchor_count] = np.where(
                valid_path,
                np.sqrt(np.maximum(np.square(rv) - np.square(trend), 0.0)),
                np.nan,
            )
            y_anchor[:anchor_count] = np.where(valid_log_pe, np.std(log_pe_future, axis=1, ddof=0), np.nan)
        label = pd.DataFrame(
            {
                "y_level": y_level,
                "y_log": y_log,
                "y_rv": y_rv,
                "y_trend": y_trend,
                "y_rough": y_rough,
                "y_anchor": y_anchor,
                "past_turbulence": daily["past_turbulence"].to_numpy(dtype=np.float64),
                "eligible_state": daily["eligible"].to_numpy(dtype=np.float64),
            },
            index=calendar,
        )
        past = label["past_turbulence"]
        prior = past.shift(1).rolling(PAST_QUANTILE_WINDOW, min_periods=PAST_QUANTILE_MIN_PERIODS)
        label["q70_prior"] = prior.quantile(0.70, interpolation="linear")
        label["q90_prior"] = prior.quantile(0.90, interpolation="linear")
        label["risk_set"] = past <= label["q70_prior"]
        label["hazard_event"] = np.where(
            label["risk_set"],
            (label["y_level"] > label["q90_prior"]).astype(float),
            np.nan,
        )
        if anchors is not None:
            label = label.loc[label.index.isin(anchors)]
        label["symbol"] = symbol
        pieces.append(label.reset_index(names="date").set_index(["date", "symbol"]))
    labels = pd.concat(pieces).sort_index()
    return labels


def _discover_cache_parts(prefix: str) -> list[Path]:
    return sorted(_cache_writer().root.glob(f"{prefix}__*.parquet"))


def _cache_parts_by_key(prefix: str) -> dict[str, Path]:
    marker = f"{prefix}__"
    result: dict[str, Path] = {}
    for path in _discover_cache_parts(prefix):
        if not path.stem.startswith(marker):
            raise TrainingContractError(f"无法解析 {prefix} cache 文件名: {path.name}")
        key = path.stem[len(marker) :]
        if key in result:
            raise TrainingContractError(f"{prefix} cache 分片键重复: {key}")
        result[key] = path
    return result


def _normalise_training_cache_index(frame: pd.DataFrame, label: str) -> pd.DataFrame:
    if frame.index.names != ["date", "symbol"]:
        raise TrainingContractError(f"{label} cache index 必须为 (date, symbol)")
    frame.index = pd.MultiIndex.from_arrays(
        [pd.to_datetime(frame.index.get_level_values("date")), frame.index.get_level_values("symbol")],
        names=["date", "symbol"],
    )
    frame = frame.sort_index()
    if frame.index.has_duplicates:
        duplicated = frame.index[frame.index.duplicated()].unique()[:3]
        raise TrainingContractError(f"{label} cache 分片内重复: {list(duplicated)}")
    return frame


def _iter_feature_state_cache_parts(
    contract: FactorContract,
) -> Iterable[tuple[str, pd.DataFrame, pd.DataFrame]]:
    """逐桶读取 feature/state，禁止把全市场逐日 state 一次性拼入内存。"""

    feature_paths = _cache_parts_by_key("features")
    state_paths = _cache_parts_by_key("state")
    if not feature_paths or not state_paths:
        raise MissingResearchCacheError(
            "缺少 features/state research cache；先运行 build-features，禁止伪造或 fallback"
        )
    if feature_paths.keys() != state_paths.keys():
        missing_state = sorted(feature_paths.keys() - state_paths.keys())
        missing_features = sorted(state_paths.keys() - feature_paths.keys())
        raise MissingResearchCacheError(
            "features/state cache 分片不配对："
            f"missing_state={missing_state[:3]}, missing_features={missing_features[:3]}"
        )
    for key in sorted(feature_paths):
        features = _normalise_training_cache_index(
            pd.read_parquet(feature_paths[key]),
            f"features[{key}]",
        )
        state = _normalise_training_cache_index(
            pd.read_parquet(state_paths[key]),
            f"state[{key}]",
        )
        missing = [name for name in contract.feature_names if name not in features.columns]
        if missing:
            raise TrainingContractError(f"feature cache 缺 schema 字段: {missing[:12]}")
        yield key, _eligible_feature_rows(features), state


def _read_market_cache(contract: FactorContract) -> pd.DataFrame:
    paths = _discover_cache_parts("market")
    if not paths:
        raise MissingResearchCacheError("缺少 market research cache；先运行 build-features，禁止重算或 fallback")
    frame = pd.concat([pd.read_parquet(path) for path in paths]).sort_index()
    frame.index = pd.DatetimeIndex(pd.to_datetime(frame.index), name="date")
    if frame.index.has_duplicates:
        duplicated = frame.index[frame.index.duplicated()].unique()[:3]
        raise TrainingContractError(f"market cache 跨分片重复: {list(duplicated)}")
    required = set(_market_state_columns(contract))
    missing = required.difference(frame.columns)
    if missing:
        raise TrainingContractError(f"market cache 缺列: {sorted(missing)}")
    return frame


@dataclass(frozen=True)
class MonthTrainingPlan:
    month: str
    train_asof: pd.Timestamp
    max_feature_anchor: pd.Timestamp
    validation_start: pd.Timestamp
    validation_end: pd.Timestamp
    subtrain_end: pd.Timestamp
    serving_start: pd.Timestamp
    serving_end: pd.Timestamp


def make_month_plan(month: str, calendar: pd.DatetimeIndex) -> MonthTrainingPlan:
    cal = _normalise_dates(calendar)
    month_start, month_end = _month_bounds(month)
    service = cal[(cal >= month_start) & (cal <= month_end)]
    if service.empty:
        raise ValueError(f"{month} 没有交易日")
    train_pos = int(cal.searchsorted(service[0], side="left")) - 1
    if train_pos < 0:
        raise ValueError(f"{month} 之前没有 train_asof")
    train_asof = cal[train_pos]
    max_pos = train_pos - LABEL_HORIZON
    if max_pos < 0:
        raise ValueError("没有足够的未来20日标签隔离")
    max_anchor = cal[max_pos]
    validation_end_pos = max_pos
    validation_start_pos = validation_end_pos - VALIDATION_DAYS + 1
    subtrain_end_pos = validation_start_pos - PURGE_DAYS - 1
    if validation_start_pos < 0 or subtrain_end_pos < 0:
        raise ValueError("交易日历不足以形成 252日验证 + 20日 purge")
    research_pos = int(cal.get_indexer([RESEARCH_START])[0])
    if research_pos < 0 or max_pos - research_pos + 1 < MIN_TRAIN_DAYS:
        raise ValueError(f"{month} 尚未满足至少 {MIN_TRAIN_DAYS} 个交易日的 expanding history")
    return MonthTrainingPlan(
        month=month,
        train_asof=train_asof,
        max_feature_anchor=max_anchor,
        validation_start=cal[validation_start_pos],
        validation_end=cal[validation_end_pos],
        subtrain_end=cal[subtrain_end_pos],
        serving_start=service[0],
        serving_end=service[-1],
    )


def _sample_mask(
    table: pd.DataFrame,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    hazard: bool,
) -> np.ndarray:
    dates = pd.DatetimeIndex(table.index.get_level_values("date"))
    mask = (dates >= start) & (dates <= end)
    mask &= table["eligible"].eq(1.0).to_numpy()
    mask &= np.isfinite(table["y_level"].to_numpy(dtype=np.float64))
    if hazard:
        mask &= table["risk_set"].fillna(False).to_numpy(dtype=bool)
        mask &= np.isfinite(table["hazard_event"].to_numpy(dtype=np.float64))
    return np.asarray(mask, dtype=bool)


def _input_watermarks(contract: FactorContract, adapter: MatrixAdapter) -> dict[str, Any]:
    classes = {cls.factor_code: cls for cls in load_factor_classes(_factor_path())}
    matrix_fields: set[str] = {CALENDAR_MATRIX, *MEMBERSHIP_MATRICES}
    visited: set[str] = set()

    def visit(field: str) -> None:
        if field in visited:
            return
        visited.add(field)
        factor_class = classes.get(field)
        if factor_class is None:
            matrix_fields.add(field)
            return
        for dependency in factor_class.definition().dependencies:
            visit(dependency.field)

    for dependency in contract.dependencies:
        visit(dependency.field)
    ordered_fields = tuple(sorted(matrix_fields))
    cache_key = (str(adapter.matrix_root.resolve()), ordered_fields)
    cached = _INPUT_WATERMARK_CACHE.get(cache_key)
    if cached is not None:
        return {field: dict(value) for field, value in cached.items()}

    def inspect(field: str) -> tuple[str, dict[str, Any]]:
        local_adapter = MatrixAdapter(
            matrix_root=adapter.matrix_root,
            code_style=adapter.code_style,
            auto_update=False,
        )
        metadata = local_adapter.inspect(field, warn_stale=False)
        return field, {
            "rows": int(metadata["rows"]),
            "cols": int(metadata["cols"]),
            "mtime": float(metadata["mtime"]),
            "size_bytes": int(metadata["size_bytes"]),
            "watermark": metadata.get("watermark"),
        }

    with ThreadPoolExecutor(max_workers=min(8, len(ordered_fields))) as pool:
        watermarks = dict(pool.map(inspect, ordered_fields))
    _INPUT_WATERMARK_CACHE[cache_key] = watermarks
    return {field: dict(value) for field, value in watermarks.items()}


def _head_manifest(head: HeadFit) -> dict[str, Any]:
    return {
        "sample_count": head.sample_count,
        "date_count": head.date_count,
        "selected_hyperparameters": list(head.selected_hyperparameters),
        "validation_scores": list(head.validation_scores),
        "constant_features": [
            name
            for name, constant in zip(head.preprocessor.names, head.preprocessor.constant_mask, strict=True)
            if constant
        ],
        "std_fallback_features": [
            name
            for name, fallback in zip(
                head.preprocessor.names,
                head.preprocessor.std_fallback_mask,
                strict=True,
            )
            if fallback
        ],
    }


def _artifact_model_arrays(severity: HeadFit, hazard: HeadFit) -> dict[str, np.ndarray]:
    """生成 factor.py exact loader 要求的唯一 2 heads × 4 stages 格式。"""

    arrays: dict[str, np.ndarray] = {}
    heads = {"hazard": hazard, "severity": severity}
    for head_name, head in heads.items():
        for stage_no, (stage_name, endpoint) in enumerate(
            zip(("M0", "M1", "M2", "M3"), STAGE_FEATURE_COUNTS, strict=True)
        ):
            prefix = f"{head_name}_{stage_name.lower()}"
            arrays[f"{prefix}_coef"] = np.asarray(head.coefficients[stage_no, :endpoint], dtype=np.float64)
            arrays[f"{prefix}_intercept"] = np.asarray(head.intercepts[stage_no], dtype=np.float64)
            arrays[f"{prefix}_fill"] = np.asarray(head.preprocessor.median[:endpoint], dtype=np.float64)
            arrays[f"{prefix}_scale"] = np.asarray(head.preprocessor.scale[:endpoint], dtype=np.float64)
            arrays[f"{prefix}_constant"] = np.asarray(head.preprocessor.constant_mask[:endpoint], dtype=np.uint8)
    return arrays


def _finalize_manifest(manifest: Mapping[str, Any], model_arrays: Mapping[str, np.ndarray]) -> dict[str, Any]:
    final = {key: value for key, value in manifest.items() if key not in {"payload_hash", "manifest_hash"}}
    final["payload_hash"] = _payload_hash(model_arrays)
    final["manifest_hash"] = _sha256_bytes(_canonical_json_bytes(final))
    return final


def _artifact_arrays(
    manifest: Mapping[str, Any], severity: HeadFit, hazard: HeadFit
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    model_arrays = _artifact_model_arrays(severity, hazard)
    final_manifest = _finalize_manifest(manifest, model_arrays)
    arrays = dict(model_arrays)
    arrays["manifest_json"] = np.asarray(_canonical_json_bytes(final_manifest).decode("utf-8"))
    return arrays, final_manifest


def write_month_artifact(
    output_dir: Path,
    month: str,
    manifest: Mapping[str, Any],
    severity: HeadFit,
    hazard: HeadFit,
    *,
    overwrite: bool = False,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{month}.pt"
    registry_path = output_dir / "monthly_registry.json"
    arrays, final_manifest = _artifact_arrays(manifest, severity, hazard)
    artifact_bytes = _npz_bytes(arrays)
    with _ARTIFACT_REGISTRY_LOCK:
        if registry_path.exists():
            registry = json.loads(registry_path.read_text(encoding="utf-8"))
        else:
            registry = {
                "artifact_format": ARTIFACT_FORMAT,
                "checkpoint_version": CHECKPOINT_VERSION,
                "months": {},
            }
        if registry.get("checkpoint_version") != CHECKPOINT_VERSION:
            if not overwrite:
                raise ValueError("registry checkpoint_version与当前训练器不一致")
            registry = {
                "artifact_format": ARTIFACT_FORMAT,
                "checkpoint_version": CHECKPOINT_VERSION,
                "months": {},
            }
        months = registry.setdefault("months", {})
        if month in months and not overwrite:
            raise FileExistsError(f"registry 已存在月份 {month}，拒绝覆盖")
        _atomic_write_bytes(path, artifact_bytes, overwrite=overwrite)
        digest = _sha256_file(path)
        months[month] = {
            "path": path.name,
            "sha256": digest,
            "manifest_sha256": final_manifest["manifest_hash"],
            "payload_sha256": final_manifest["payload_hash"],
            "train_asof": final_manifest["train_asof"],
            "serving_start": final_manifest["serving_start"],
            "serving_end": final_manifest["serving_end"],
        }
        registry["months"] = dict(sorted(months.items()))
        _atomic_write_json(registry_path, registry, overwrite=True)
    return path


def _prepare_training_table(
    contract: FactorContract,
    calendar: pd.DatetimeIndex,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """逐桶构造训练表，避免全市场逐日 state 与 101 列特征同时常驻。

    feature cache 在写入时已经按冻结 eligibility 过滤；每个桶的逐日 state
    只在标签生成期间存活，join 完即释放。最终只拼接真正会进入至少一个 head
    的全局锚点样本。
    """

    anchors = global_anchor_dates(calendar)
    pieces: list[pd.DataFrame] = []
    seen_symbols: set[str] = set()
    for key, features, state in _iter_feature_state_cache_parts(contract):
        labels = _forward_labels(state, calendar, anchor_dates=anchors)
        table = features.join(labels, how="inner", rsuffix="_state")
        table_dates = pd.DatetimeIndex(table.index.get_level_values("date"))
        table = table.loc[table_dates.isin(anchors)]
        if table.empty:
            raise TrainingContractError(f"cache分片 {key} 未生成任何可训练锚点")
        table["severity_target"] = np.log1p(table["y_level"])
        symbols = set(map(str, table.index.get_level_values("symbol").unique()))
        overlap = seen_symbols.intersection(symbols)
        if overlap:
            raise TrainingContractError(f"cache分片 {key} 与既有分片股票重复: {sorted(overlap)[:3]}")
        seen_symbols.update(symbols)
        pieces.append(table)
        del features, state, labels, table
    if not pieces:
        raise MissingResearchCacheError("未找到可训练的feature/state cache分片")
    combined = pd.concat(pieces, axis=0).sort_index()
    if combined.index.has_duplicates:
        duplicated = combined.index[combined.index.duplicated()].unique()[:3]
        raise TrainingContractError(f"训练表跨分片重复: {list(duplicated)}")
    return combined, _read_market_cache(contract)


def _train_month_from_table(
    month: str,
    *,
    contract: FactorContract,
    calendar: pd.DatetimeIndex,
    table: pd.DataFrame,
    market_state: pd.DataFrame,
    input_watermarks: Mapping[str, Any],
    overwrite: bool,
) -> Path:
    plan = make_month_plan(month, calendar)
    expected_anchors = global_anchor_dates(calendar)
    expected_anchors = expected_anchors[
        (expected_anchors >= RESEARCH_START) & (expected_anchors <= plan.max_feature_anchor)
    ]
    available_anchors = pd.DatetimeIndex(table.index.get_level_values("date").unique())
    missing_anchors = expected_anchors.difference(available_anchors)
    if len(missing_anchors):
        raise MissingResearchCacheError(
            f"{month} 训练表缺 {len(missing_anchors)} 个全局锚点；首个缺口={missing_anchors[0].date()}，禁止缩短训练窗"
        )
    feature_columns = list(contract.feature_names)

    def head_arrays(
        *, hazard_head: bool, target: str
    ) -> tuple[
        np.ndarray,
        np.ndarray,
        pd.DatetimeIndex,
        np.ndarray,
        np.ndarray,
    ]:
        mask = _sample_mask(
            table,
            start=RESEARCH_START,
            end=plan.max_feature_anchor,
            hazard=hazard_head,
        )
        if not mask.any():
            raise TrainingContractError(f"{month} 的 {'hazard' if hazard_head else 'severity'} 全样本为空")
        values = table.loc[mask, feature_columns].to_numpy(dtype=np.float64)
        target_values = table.loc[mask, target].to_numpy(dtype=np.float64)
        dates = pd.DatetimeIndex(table.index.get_level_values("date")[mask])
        subtrain = dates <= plan.subtrain_end
        validation = (dates >= plan.validation_start) & (dates <= plan.validation_end)
        if not subtrain.any() or not validation.any():
            raise TrainingContractError(f"{month} 的 {'hazard' if hazard_head else 'severity'} 子训练或验证样本为空")
        return values, target_values, dates, subtrain, validation

    severity_x, severity_y, severity_dates, severity_sub, severity_val = head_arrays(
        hazard_head=False, target="severity_target"
    )
    severity = _fit_severity_head(
        severity_x[severity_sub],
        severity_y[severity_sub],
        severity_dates[severity_sub],
        severity_x[severity_val],
        severity_y[severity_val],
        severity_dates[severity_val],
        severity_x,
        severity_y,
        severity_dates,
        feature_columns,
        contract.indicator_mask,
    )
    del severity_x, severity_y, severity_dates, severity_sub, severity_val

    hazard_x, hazard_y, hazard_dates, hazard_sub, hazard_val = head_arrays(hazard_head=True, target="hazard_event")
    hazard = _fit_hazard_head(
        hazard_x[hazard_sub],
        hazard_y[hazard_sub],
        hazard_dates[hazard_sub],
        hazard_x[hazard_val],
        hazard_y[hazard_val],
        hazard_dates[hazard_val],
        hazard_x,
        hazard_y,
        hazard_dates,
        feature_columns,
        contract.indicator_mask,
    )
    del hazard_x, hazard_y, hazard_dates, hazard_sub, hazard_val
    if plan.train_asof not in market_state.index:
        raise MissingResearchCacheError(f"market cache 缺 symbol_universe_asof={plan.train_asof.date()}")
    symbol_count_value = float(market_state.loc[plan.train_asof, "universe_member_count"])
    if not np.isfinite(symbol_count_value) or symbol_count_value <= 0.0:
        raise TrainingContractError(f"{plan.train_asof.date()} universe_member_count 无效")
    symbol_count = int(round(symbol_count_value))
    manifest: dict[str, Any] = {
        "artifact_format": ARTIFACT_FORMAT,
        "artifact_format_version": 1,
        "checkpoint_version": CHECKPOINT_VERSION,
        "spec_version": SPEC_VERSION,
        "serving_month": month,
        "train_asof": str(plan.train_asof.date()),
        "label_cutoff": str(plan.train_asof.date()),
        "max_feature_anchor": str(plan.max_feature_anchor.date()),
        "serving_start": str(plan.serving_start.date()),
        "serving_end": str(plan.serving_end.date()),
        "symbol_universe_asof": str(plan.train_asof.date()),
        "symbol_count": symbol_count,
        "universe_policy": contract.module.UNIVERSE_POLICY,
        "eligibility_policy": contract.module.ELIGIBILITY_POLICY,
        "feature_schema": list(contract.feature_names),
        "feature_schema_hash": contract.feature_schema_hash,
        "stage_endpoints": dict(zip(("M0", "M1", "M2", "M3"), STAGE_FEATURE_COUNTS, strict=True)),
        "scaler": contract.module.SCALER_POLICY,
        "severity_target": "log1p(y_level); serving output applies expm1 then clips at zero",
        "hyperparameters": {
            "severity": _head_manifest(severity),
            "hazard": _head_manifest(hazard),
        },
        "spec_hash": contract.spec_hash,
        "code_hash": contract.code_hash,
        "research_source_sha256": contract.research_source_sha256,
        "training_source_sha256": _sha256_file(Path(__file__).resolve()),
        "input_matrix_watermarks": dict(input_watermarks),
        "model_inventory": [f"{head}:{stage}" for head in ("hazard", "severity") for stage in ("M0", "M1", "M2", "M3")],
        "global_stride": GLOBAL_STRIDE,
        "validation_days": VALIDATION_DAYS,
        "purge_days": PURGE_DAYS,
    }
    output_dir = _artifact_output_dir()
    return write_month_artifact(output_dir, month, manifest, severity, hazard, overwrite=overwrite)


def train_month(month: str, *, overwrite: bool = False) -> Path:
    contract = load_factor_contract()
    adapter = MatrixAdapter(code_style="wind")
    calendar = _calendar(adapter, contract)
    table, market_state = _prepare_training_table(contract, calendar)
    input_watermarks = _input_watermarks(contract, adapter)
    return _train_month_from_table(
        month,
        contract=contract,
        calendar=calendar,
        table=table,
        market_state=market_state,
        input_watermarks=input_watermarks,
        overwrite=overwrite,
    )


def train_range(
    start_month: str,
    end_month: str,
    *,
    overwrite: bool = False,
    workers: int = 1,
) -> list[Path]:
    """只加载一次 cache/labels，随后在共享只读训练表上逐月 walk-forward。"""

    if workers < 1:
        raise ValueError("workers 必须为正整数")

    contract = load_factor_contract()
    adapter = MatrixAdapter(code_style="wind")
    calendar = _calendar(adapter, contract)
    table, market_state = _prepare_training_table(contract, calendar)
    input_watermarks = _input_watermarks(contract, adapter)
    months = _month_sequence(start_month, end_month)

    def train_one(month: str) -> Path:
        return _train_month_from_table(
            month,
            contract=contract,
            calendar=calendar,
            table=table,
            market_state=market_state,
            input_watermarks=input_watermarks,
            overwrite=overwrite,
        )

    if workers == 1 or len(months) == 1:
        return [train_one(month) for month in months]
    with ThreadPoolExecutor(max_workers=min(workers, len(months))) as pool:
        return list(pool.map(train_one, months))


def plan_months(start_month: str, end_month: str) -> list[dict[str, Any]]:
    contract = load_factor_contract()
    adapter = MatrixAdapter(code_style="wind")
    calendar = _calendar(adapter, contract)
    output_dir = _artifact_output_dir()
    rows: list[dict[str, Any]] = []
    for month in _month_sequence(start_month, end_month):
        plan = make_month_plan(month, calendar)
        artifact = output_dir / f"{month}.pt"
        rows.append(
            {
                **dataclasses.asdict(plan),
                "artifact": str(artifact),
                "artifact_exists": artifact.exists(),
            }
        )
    return rows


def _selftest_head_data(
    indicator: np.ndarray, seed: int = 20260720
) -> tuple[np.ndarray, np.ndarray, np.ndarray, pd.DatetimeIndex, int, int]:
    rng = np.random.default_rng(seed)
    n_dates = 90
    per_date = rng.integers(12, 29, size=n_dates)
    dates = pd.DatetimeIndex(pd.Timestamp("2017-01-03") + pd.to_timedelta(np.arange(n_dates), unit="D"))
    repeated = dates.repeat(per_date)
    n = len(repeated)
    x = rng.normal(size=(n, STAGE_FEATURE_COUNTS[-1]))
    x[rng.random(size=x.shape) < 0.03] = np.nan
    x[:, indicator] = rng.integers(0, 2, size=(n, int(indicator.sum())))
    constant_column = int(np.flatnonzero(~indicator)[8])
    fallback_column = int(np.flatnonzero(~indicator)[9])
    x[:, constant_column] = 7.0
    x[:, fallback_column] = 1.0
    x[::10, fallback_column] = 0.0
    signal = np.nan_to_num(x[:, 0]) * 0.45 - np.nan_to_num(x[:, 2]) * 0.25
    severity = 0.7 + signal + rng.normal(scale=0.6, size=n)
    hazard = (signal + rng.normal(scale=1.0, size=n) > 0.2).astype(float)
    return x, severity, hazard, repeated, constant_column, fallback_column


def selftest() -> None:
    contract = load_factor_contract()
    indicator = contract.indicator_mask
    x, severity_y, hazard_y, dates, constant_column, fallback_column = _selftest_head_data(indicator)
    names = contract.feature_names
    split_a = int(len(x) * 0.55)
    split_b = int(len(x) * 0.76)
    severity = _fit_severity_head(
        x[:split_a],
        severity_y[:split_a],
        dates[:split_a],
        x[split_a:split_b],
        severity_y[split_a:split_b],
        dates[split_a:split_b],
        x,
        severity_y,
        dates,
        names,
        indicator,
    )
    hazard = _fit_hazard_head(
        x[:split_a],
        hazard_y[:split_a],
        dates[:split_a],
        x[split_a:split_b],
        hazard_y[split_a:split_b],
        dates[split_a:split_b],
        x,
        hazard_y,
        dates,
        names,
        indicator,
    )
    assert severity.coefficients.shape == (4, 101)
    assert hazard.coefficients.shape == (4, 101)
    assert severity.preprocessor.constant_mask[constant_column]
    assert severity.preprocessor.std_fallback_mask[fallback_column]
    assert not severity.preprocessor.constant_mask[fallback_column]
    assert not np.any(severity.preprocessor.constant_mask & severity.preprocessor.std_fallback_mask)
    z = hazard.preprocessor.transform(x[:20])
    assert np.unique(z[:, fallback_column]).size == 2
    probability = 1.0 / (1.0 + np.exp(-(z @ hazard.coefficients[3] + hazard.intercepts[3])))
    assert np.isfinite(probability).all() and ((0.0 <= probability) & (probability <= 1.0)).all()
    weights = equal_date_weights(dates)
    totals = pd.Series(weights, index=dates).groupby(level=0).sum().to_numpy()
    assert np.allclose(totals, totals[0])

    calendar = pd.bdate_range(RESEARCH_START, periods=1800)
    anchors = global_anchor_dates(calendar)
    assert (calendar.get_indexer(anchors) % GLOBAL_STRIDE == 0).all()
    prior_index = pd.MultiIndex.from_product(
        [pd.bdate_range("2007-01-02", periods=800), ["000001.SZ"]],
        names=["date", "symbol"],
    )
    prior_values = pd.Series(np.arange(800, dtype=np.float64), index=prior_index)
    q70 = _rolling_prior_quantile(prior_values, 0.70)
    assert np.isclose(q70.iloc[756], np.quantile(np.arange(756), 0.70, method="linear"))
    assert not np.isnan(q70.iloc[755])
    prior_q = np.linspace(1.0, 2.0, 800)
    prior_state = pd.DataFrame(
        {
            "q": prior_q,
            "log_q": np.log(prior_q),
            "log_pe": np.log(prior_q + 10.0),
            "past_turbulence": np.arange(800, dtype=np.float64),
            "eligible": 1.0,
        },
        index=prior_index,
    )
    begin_labels = _forward_labels(
        prior_state,
        pd.DatetimeIndex(prior_index.get_level_values("date").unique()),
        anchor_dates=pd.DatetimeIndex([prior_index.get_level_values("date")[756]]),
    )
    assert np.isclose(
        begin_labels.iloc[0]["q70_prior"],
        np.quantile(np.arange(756), 0.70, method="linear"),
    )
    label_calendar = pd.bdate_range("2015-01-05", periods=50)
    label_index = pd.MultiIndex.from_product([label_calendar, ["000001.SZ", "000002.SZ"]], names=["date", "symbol"])
    q_values = np.tile(np.linspace(1.0, 2.0, len(label_calendar)), 2).reshape(2, -1).T.ravel()
    label_state = pd.DataFrame(
        {
            "q": q_values,
            "log_q": np.log(q_values),
            "log_pe": np.log(q_values + 10.0),
            "past_turbulence": 0.1,
            "eligible": 1.0,
        },
        index=label_index,
    )
    vectorized_labels = _forward_labels(label_state, label_calendar)
    first_symbol_q = label_state.xs("000001.SZ", level="symbol")["q"]
    assert np.isclose(
        vectorized_labels.loc[(label_calendar[0], "000001.SZ"), "y_level"],
        np.std(first_symbol_q.iloc[1:21], ddof=0),
    )
    manifest = {
        "artifact_format": ARTIFACT_FORMAT,
        "artifact_format_version": 1,
        "checkpoint_version": CHECKPOINT_VERSION,
        "spec_version": SPEC_VERSION,
        "serving_month": "2018-01",
        "train_asof": "2017-12-29",
        "label_cutoff": "2017-12-29",
        "max_feature_anchor": "2017-11-30",
        "serving_start": "2018-01-02",
        "serving_end": "2018-01-31",
        "symbol_universe_asof": "2017-12-29",
        "symbol_count": 100,
        "universe_policy": contract.module.UNIVERSE_POLICY,
        "eligibility_policy": contract.module.ELIGIBILITY_POLICY,
        "feature_schema": list(contract.feature_names),
        "feature_schema_hash": contract.feature_schema_hash,
        "stage_endpoints": dict(zip(("M0", "M1", "M2", "M3"), STAGE_FEATURE_COUNTS, strict=True)),
        "scaler": contract.module.SCALER_POLICY,
        "hyperparameters": {
            "severity": _head_manifest(severity),
            "hazard": _head_manifest(hazard),
        },
        "spec_hash": contract.spec_hash,
        "code_hash": contract.code_hash,
        "research_source_sha256": contract.research_source_sha256,
        "training_source_sha256": _sha256_file(Path(__file__).resolve()),
        "input_matrix_watermarks": {
            field: {
                "rows": 1,
                "cols": 1,
                "mtime": 0.0,
                "size_bytes": 1,
                "watermark": "2017-12-29",
            }
            for field in contract.module.EXPECTED_INPUT_MATRIX_FIELDS
        },
        "model_inventory": [f"{head}:{stage}" for head in ("hazard", "severity") for stage in ("M0", "M1", "M2", "M3")],
        "global_stride": GLOBAL_STRIDE,
        "validation_days": VALIDATION_DAYS,
        "purge_days": PURGE_DAYS,
    }
    with tempfile.TemporaryDirectory() as tmp:
        path = write_month_artifact(Path(tmp), "2018-01", manifest, severity, hazard)
        arrays = _load_safe_npz(path)
        assert len(arrays) == 41
        restored = json.loads(str(arrays["manifest_json"].item()))
        assert restored["payload_hash"] == _payload_hash(
            {name: value for name, value in arrays.items() if name != "manifest_json"}
        )
        original_root = contract.module._artifact_root
        contract.module._artifact_root = lambda: Path(tmp)
        try:
            loaded = contract.module._load_monthly_artifact(
                "2018-01-02",
                "hazard",
                pd.bdate_range("2017-06-01", "2018-01-02"),
            )
        finally:
            contract.module._artifact_root = original_root
        assert loaded["coef"].shape == (101,)
        registry = json.loads((Path(tmp) / "monthly_registry.json").read_text(encoding="utf-8"))
        assert registry["months"]["2018-01"]["sha256"] == _sha256_file(path)
    print("selftest: PASS")


def _json_default(value: Any) -> Any:
    if isinstance(value, pd.Timestamp):
        return str(value.date())
    if isinstance(value, Path):
        return str(value)
    raise TypeError(type(value).__name__)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser("plan", help="显示月度训练边界与 artifact 状态")
    plan.add_argument("start_month")
    plan.add_argument("end_month")

    upstream = sub.add_parser("build-upstreams", help="PIT 回放并缓存内部上游因子")
    upstream.add_argument("start")
    upstream.add_argument("end")
    upstream.add_argument("--overwrite", action="store_true")

    features = sub.add_parser("build-features", help="PIT 回放并缓存训练特征/逐日标签状态")
    features.add_argument("start")
    features.add_argument("end")
    feature_mode = features.add_mutually_exclusive_group()
    feature_mode.add_argument("--overwrite", action="store_true")
    feature_mode.add_argument(
        "--resume",
        action="store_true",
        help="校验build contract后复用完整market/股票桶，损坏或半写桶重算",
    )
    features.add_argument("--workers", type=int, default=1)

    one = sub.add_parser("train-month", help="训练单个月份的 4阶段×2头")
    one.add_argument("month")
    one.add_argument("--overwrite", action="store_true")

    many = sub.add_parser("train-range", help="按月依次训练一个闭区间")
    many.add_argument("start_month")
    many.add_argument("end_month")
    many.add_argument("--overwrite", action="store_true")
    many.add_argument("--workers", type=int, default=1)

    sub.add_parser("selftest", help="不接触真实数据的 deterministic 合约自检")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "selftest":
        selftest()
        return 0
    if args.command == "plan":
        print(
            json.dumps(
                plan_months(args.start_month, args.end_month), ensure_ascii=False, indent=2, default=_json_default
            )
        )
        return 0
    if args.command == "build-upstreams":
        paths = build_upstreams(args.start, args.end, overwrite=args.overwrite)
        print(json.dumps([str(path) for path in paths], ensure_ascii=False, indent=2))
        return 0
    if args.command == "build-features":
        paths = build_features(
            args.start,
            args.end,
            overwrite=args.overwrite,
            resume=args.resume,
            workers=args.workers,
        )
        print(json.dumps([str(path) for path in paths], ensure_ascii=False, indent=2))
        return 0
    if args.command == "train-month":
        print(train_month(args.month, overwrite=args.overwrite))
        return 0
    if args.command == "train-range":
        outputs = train_range(
            args.start_month,
            args.end_month,
            overwrite=args.overwrite,
            workers=args.workers,
        )
        print(json.dumps([str(path) for path in outputs], ensure_ascii=False, indent=2))
        return 0
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
