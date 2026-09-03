"""传统因子与 current AI 因子的多域多头监控框架。

本文件遵循 SPEC 的两层职责：

1. 注册层冻结非 other standard 因子、28 个 current AI 因子、域、参数与指标；
2. ``Strategy`` 只运行一个 factor-domain-frequency-side 候选账户，批量研究通过工厂展开。

域数据只通过 ``MatrixAdapter`` 在 ``prepare`` 阶段加载。standard factor raw
score 属于 factor result 域，路径由 StateIndex + ``factor_result_root`` 解析。
``handle_bar`` 只消费 T+1 执行日目标，不访问任何外部文件。
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from rqalpha.apis import order_shares
from rqalpha.const import ORDER_STATUS

from quant_core.data.matrix import MatrixAdapter
from quant_core.runtime.paths import factor_result_root
from quant_core.state_index.query import get_entity, list_entities
from quant_core.strategy import StrategyBase
from strategy.panyue.tool.factor_domain_monitor.exploration.holding_market_metrics import (
    HOLDING_METRIC_DEFINITIONS,
    HOLDING_METRIC_HORIZONS,
    HOLDING_METRIC_MIN_PERIODS,
)
from strategy.panyue.tool.factor_domain_monitor.exploration.holding_market_metrics import (
    build_holding_market_metric_artifact as _build_holding_market_metric_artifact,
)

LOGGER = logging.getLogger(__name__)

FACTOR_POOL_ID = "all_factor_current_v1"
PARAMETER_SET_ID = "periodic_extreme_group_v3"
METRIC_SET_ID = "multi_horizon_v4"
DOMAIN_SET_ID = "broad_v1"

TRADING_CALENDAR_MATRIX = "ricequant_cn_all_market_trading_calendar_1d_is_open"
ST_MATRIX = "ricequant_cn_cs_st"
SUSPENDED_MATRIX = "ricequant_cn_eq_stock_quote_1d_suspended"
INDEX_CLOSE_MATRIX = "ricequant_cn_eq_index_quote_1d_close"
INDEX_FREE_FLOAT_MV_MATRIX = "gild_cn_eq_index_valuation_1d_free_float_mv"
STOCK_CLOSE_ADJ_MATRIX = "ricequant_cn_eq_stock_quote_1d_close_adj"
STOCK_MARKET_WATERMARK_MATRICES: tuple[str, ...] = (
    "ricequant_cn_eq_stock_quote_1d_open",
    "ricequant_cn_eq_stock_quote_1d_high",
    "ricequant_cn_eq_stock_quote_1d_low",
    "ricequant_cn_eq_stock_quote_1d_close",
    "ricequant_cn_eq_stock_quote_1d_volume",
    "ricequant_cn_eq_stock_quote_1d_total_turnover",
    "ricequant_cn_eq_stock_quote_1d_prev_close",
    "ricequant_cn_eq_stock_quote_1d_adj_factor",
    "ricequant_cn_eq_stock_quote_1d_limit_up",
    "ricequant_cn_eq_stock_quote_1d_limit_down",
    STOCK_CLOSE_ADJ_MATRIX,
    ST_MATRIX,
    SUSPENDED_MATRIX,
)
BACKTEST_START_DATE = "2019-12-31"
END_DATE_POLICY = "dynamic_market_factor_watermark"
SINGLE_SIDE_COST = 0.0015
VOLUME_LIMIT_PCT = 0.05
MARKET_ORDER_MAX_SHARES = 50_000
ROUND_LOT = 100


def _is_star_stock(symbol: str) -> bool:
    code = str(symbol).split(".", 1)[0].zfill(6)
    return code.startswith(("688", "689"))


def _is_bj_stock(symbol: str) -> bool:
    code = str(symbol).split(".", 1)[0].zfill(6)
    return code.startswith(("43", "82", "83", "87"))


def _round_order_quantity(symbol: str, quantity: int, *, full_liquidation: bool = False) -> int:
    """把目标差额整理为交易所允许的单笔申报数量。"""
    amount = int(quantity)
    if amount == 0 or full_liquidation:
        return amount
    if _is_star_stock(symbol):
        return 0 if abs(amount) < 200 else amount
    if _is_bj_stock(symbol):
        return 0 if abs(amount) < 100 else amount
    return math.trunc(amount / ROUND_LOT) * ROUND_LOT


def _daily_quantity_cap(symbol: str, volume: float) -> int:
    if not math.isfinite(volume) or volume <= 0.0:
        return 0
    amount = min(int(np.rint(volume * VOLUME_LIMIT_PCT)), MARKET_ORDER_MAX_SHARES)
    lot = 1 if _is_star_stock(symbol) or _is_bj_stock(symbol) else ROUND_LOT
    return max((amount // lot) * lot, 0)

CURRENT_AI_FACTOR_CODES: tuple[str, ...] = (
    "INTERNAL_AI_DEEP_GRU",
    "INTERNAL_AI_AGRU_DAILYQUOTE_PUBLIC",
    "INTERNAL_AI_RNNFUND_PUBLIC",
    "INTERNAL_AI_RNNFUND_T20_PUBLIC",
    "INTERNAL_AI_RNNFUND_MOMENTUM",
    "INTERNAL_AI_RNNFUND_BETA_PUBLIC",
    "INTERNAL_AI_RNNCOMBHS300SZ50_PUBLIC",
    "INTERNAL_AI_RNNCOMBZZ500ZZ1000_PUBLIC",
    "INTERNAL_AI_RNNCOMBBETA",
    "INTERNAL_AI_TRA_PUBLIC",
    "INTERNAL_AI_FTRANS9_PUBLIC",
    "INTERNAL_AI_FACTORVAE_PUBLIC",
    "INTERNAL_AI_FACTORVAE_NEW_PUBLIC",
    "INTERNAL_AI_HIST_PUBLIC",
    "INTERNAL_AI_FACTORGCL_PUBLIC",
    "INTERNAL_AI_FIMAGE_PUBLIC",
    "INTERNAL_AI_DL_1_PUBLIC",
    "INTERNAL_AI_SCORES_V0_PUBLIC",
    "INTERNAL_AI_SCORES_V2_PUBLIC",
    "INTERNAL_AI_SCORES_V3_PUBLIC",
    "INTERNAL_AI_SCORES_V4_PUBLIC",
    "INTERNAL_AI_SCORES_V4_STYLE_PUBLIC",
    "INTERNAL_AI_SCORES_V0_HY_PUBLIC",
    "INTERNAL_AI_SCORES_V2_HY_PUBLIC",
    "INTERNAL_AI_SCORES_V3_HY_PUBLIC",
    "INTERNAL_AI_SCORES_V4_HY_PUBLIC",
    "INTERNAL_AI_SCORES_V4_STYLE_HY_PUBLIC",
    "INTERNAL_AI_SCORES_V3_HQB",
)

EXPECTED_NON_OTHER_COUNT = 281
EXPECTED_CURRENT_AI_COUNT = 28
EXPECTED_COMBINED_COUNT = 309
DECLARED_NON_OTHER_SHA256 = "a3fb154ed0ab237b2f7994318c06e93110fb32290e24029965f54aee7141bb6e"
DECLARED_CURRENT_AI_SHA256 = "c5adb62971b7c4685b6a25e33ad872feed89ba999c2af55ef738f60f50bbc733"
DECLARED_COMBINED_SHA256 = "f0bcfdec565568fc1db17265e5929bfd3726fa42c7fab481bcf208dbdde2b14b"


def _factor_result_path_from_entity(entity: Mapping[str, Any]) -> Path:
    source_path = Path(str(entity.get("source_path") or ""))
    if len(source_path.parts) < 2:
        raise ValueError(
            f"factor source_path 无法解析: {entity.get('entity_code')}={source_path}"
        )
    return (
        factor_result_root()
        / str(entity.get("category") or "")
        / source_path.parent.name
        / "score.parquet"
    )


def _resolve_factor_pool_snapshot() -> tuple[str, ...]:
    """按 SPEC 冻结 281 个非 other 因子与 28 个 current AI 因子。"""
    entities = {
        str(item["entity_code"]): item
        for item in list_entities(
            entity_type="factor_standard",
            lifecycle_state="registered",
            active_only=True,
        )
    }
    non_other = tuple(
        sorted(
            code
            for code, entity in entities.items()
            if str(entity.get("category")) != "other"
            and _factor_result_path_from_entity(entity).exists()
        )
    )
    if len(non_other) != EXPECTED_NON_OTHER_COUNT:
        raise RuntimeError(
            "非 other 因子池漂移；"
            f"expected={EXPECTED_NON_OTHER_COUNT}, actual={len(non_other)}"
        )

    missing_ai = [
        code
        for code in CURRENT_AI_FACTOR_CODES
        if code not in entities or not _factor_result_path_from_entity(entities[code]).exists()
    ]
    if missing_ai:
        raise RuntimeError(f"current AI 因子池漂移；missing_or_no_score={missing_ai}")

    overlap = sorted(set(non_other).intersection(CURRENT_AI_FACTOR_CODES))
    combined = tuple(sorted((*non_other, *CURRENT_AI_FACTOR_CODES)))
    if overlap or len(combined) != EXPECTED_COMBINED_COUNT:
        raise RuntimeError(
            "组合因子池异常；"
            f"overlap={overlap}, expected={EXPECTED_COMBINED_COUNT}, actual={len(combined)}"
        )
    return combined


FACTOR_POOL_CODES: tuple[str, ...] = _resolve_factor_pool_snapshot()


def _canonical_code_sha256(codes: Sequence[str]) -> str:
    payload = json.dumps(sorted(str(code) for code in codes), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

DOMAIN_CODES: tuple[str, ...] = (
    "csi300",
    "csi500",
    "csi1000",
    "csi800",
    "csi1800",
)
TIMING_STUDY_DOMAIN_CODES: tuple[str, ...] = ("csi300", "csi500", "csi1000")
TIMING_LOOKBACK_YEARS = 1
TIMING_MIN_HISTORY_OBSERVATIONS = 4
TIMING_MIN_CLASSIFICATION_PERIODS = 12
TIMING_SIGNAL_LABELS: tuple[int, ...] = tuple(range(10))
TIMING_SIGNAL_BINS: tuple[float, ...] = tuple(
    (signal + 1) / len(TIMING_SIGNAL_LABELS) for signal in TIMING_SIGNAL_LABELS
)
TIMING_INDICATOR_IC_FORWARD_DAYS: dict[str, int] = {"weekly": 5, "monthly": 20}
REBALANCE_FREQUENCIES: tuple[str, ...] = ("weekly", "monthly")
CANDIDATE_SIDES: tuple[str, ...] = ("top", "bottom")
EXPECTED_SELECTED_CELLS = len(FACTOR_POOL_CODES) * len(DOMAIN_CODES) * len(REBALANCE_FREQUENCIES)
EXPECTED_CANDIDATE_ACCOUNTS = EXPECTED_SELECTED_CELLS * len(CANDIDATE_SIDES)

STOCK_OBID_RE = re.compile(r"^\d{6}\.(?:XSHG|XSHE|BJSE|XBEI)$")


def _jsonable(value: Any) -> Any:
    """把注册快照转换为稳定 JSON 基元。"""
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in sorted(value.items())}
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


class _StrictRegistry:
    """共享的严格注册语义：code 唯一且禁止静默覆盖。"""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self._entries: dict[str, Any] = {}

    def _register(self, code: str, entry: Any) -> None:
        normalized = str(code).strip()
        if not normalized:
            raise ValueError(f"{self.kind} code 不能为空")
        if normalized in self._entries:
            raise KeyError(f"{self.kind} 重复注册: {normalized}")
        self._entries[normalized] = entry

    def get(self, code: str) -> Any:
        try:
            return self._entries[code]
        except KeyError as exc:
            raise KeyError(f"未注册 {self.kind}: {code}") from exc

    def keys(self) -> tuple[str, ...]:
        return tuple(self._entries)

    def __len__(self) -> int:
        return len(self._entries)


@dataclass(frozen=True)
class FactorPoolEntry:
    resolver: Callable[[], Sequence[str]]
    description: str


@dataclass(frozen=True)
class BacktestWatermark:
    """单个 factor×domain×frequency 的确定性回测水位。"""

    factor_first_value_date: pd.Timestamp
    effective_start_date: pd.Timestamp
    market_data_watermark: pd.Timestamp
    factor_value_watermark: pd.Timestamp
    first_usable_signal_date: pd.Timestamp
    last_usable_signal_date: pd.Timestamp
    natural_cycle_end: pd.Timestamp
    effective_end_date: pd.Timestamp
    cutoff_reason: str

    def as_dict(self) -> dict[str, str]:
        return {
            "start_date": self.effective_start_date.strftime("%Y-%m-%d"),
            "start_date_policy": "dynamic_factor_first_value",
            "end_date_policy": END_DATE_POLICY,
            "factor_first_value_date": self.factor_first_value_date.strftime("%Y-%m-%d"),
            "market_data_watermark": self.market_data_watermark.strftime("%Y-%m-%d"),
            "factor_value_watermark": self.factor_value_watermark.strftime("%Y-%m-%d"),
            "first_usable_signal_date": self.first_usable_signal_date.strftime("%Y-%m-%d"),
            "last_usable_signal_date": self.last_usable_signal_date.strftime("%Y-%m-%d"),
            "natural_cycle_end": self.natural_cycle_end.strftime("%Y-%m-%d"),
            "end_date": self.effective_end_date.strftime("%Y-%m-%d"),
            "cutoff_reason": self.cutoff_reason,
        }


class FactorPoolRegistry(_StrictRegistry):
    def __init__(self) -> None:
        super().__init__("factor_pool")

    def register(
        self,
        pool_id: str,
        resolver: Callable[[], Sequence[str]],
        *,
        description: str = "",
    ) -> None:
        if not callable(resolver):
            raise TypeError("factor pool resolver 必须可调用")
        self._register(pool_id, FactorPoolEntry(resolver, description))

    def resolve(self, pool_id: str) -> tuple[str, ...]:
        codes = tuple(str(code) for code in self.get(pool_id).resolver())
        if not codes:
            raise ValueError(f"factor pool 为空: {pool_id}")
        if len(codes) != len(set(codes)):
            raise ValueError(f"factor pool 存在重复 code: {pool_id}")
        return codes

    def snapshot(self) -> dict[str, Any]:
        return {
            code: {
                "resolver": entry.resolver.__name__,
                "description": entry.description,
                "factor_codes": list(self.resolve(code)),
            }
            for code, entry in self._entries.items()
        }


MembershipResolver = Callable[
    ["DomainRegistry", MatrixAdapter, pd.DatetimeIndex, dict[str, pd.DataFrame]],
    pd.DataFrame,
]


@dataclass(frozen=True)
class BenchmarkSpec:
    """域指数基准：官方单指数或按滞后规模合成的组合指数。"""

    kind: str
    components: tuple[str, ...]
    name: str
    close_matrix: str = INDEX_CLOSE_MATRIX
    weight_matrix: str | None = None
    weight_lag: int = 0

    def __post_init__(self) -> None:
        if self.kind not in {"official_index", "free_float_composite"}:
            raise ValueError(f"未知 benchmark kind: {self.kind}")
        if not self.components or len(self.components) != len(set(self.components)):
            raise ValueError("benchmark components 必须非空且唯一")
        if self.kind == "official_index" and len(self.components) != 1:
            raise ValueError("official_index 必须且只能声明一个指数代码")
        if self.kind == "free_float_composite":
            if len(self.components) < 2 or not self.weight_matrix:
                raise ValueError("free_float_composite 至少两个成分且必须声明 weight_matrix")
            if self.weight_lag != 1:
                raise ValueError("组合域基准必须使用 T-1 自由流通市值")

    def snapshot(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "components": list(self.components),
            "name": self.name,
            "close_matrix": self.close_matrix,
            "weight_matrix": self.weight_matrix,
            "weight_lag": self.weight_lag,
        }


@dataclass(frozen=True)
class DomainEntry:
    membership_resolver: MembershipResolver
    benchmark: BenchmarkSpec
    resolver_kind: str
    dependencies: tuple[str, ...]
    description: str


class DomainRegistry(_StrictRegistry):
    def __init__(self) -> None:
        super().__init__("domain")

    def register(
        self,
        domain_code: str,
        membership_resolver: MembershipResolver,
        benchmark: BenchmarkSpec,
        *,
        resolver_kind: str,
        dependencies: Sequence[str],
        description: str = "",
    ) -> None:
        if not callable(membership_resolver):
            raise TypeError("domain membership resolver 必须可调用")
        if not isinstance(benchmark, BenchmarkSpec):
            raise TypeError("domain benchmark 必须是 BenchmarkSpec")
        self._register(
            domain_code,
            DomainEntry(
                membership_resolver=membership_resolver,
                benchmark=benchmark,
                resolver_kind=resolver_kind,
                dependencies=tuple(dependencies),
                description=description,
            ),
        )

    def resolve(
        self,
        domain_code: str,
        adapter: MatrixAdapter,
        calendar: pd.DatetimeIndex,
        cache: dict[str, pd.DataFrame] | None = None,
    ) -> pd.DataFrame:
        local_cache = cache if cache is not None else {}
        if domain_code in local_cache:
            return local_cache[domain_code]
        entry: DomainEntry = self.get(domain_code)
        panel = entry.membership_resolver(self, adapter, calendar, local_cache)
        panel = panel.reindex(index=calendar).fillna(0.0)
        panel = panel.loc[:, ~panel.columns.duplicated()].sort_index(axis=1)
        panel = (panel.astype(float) > 0.5).astype("float32")
        local_cache[domain_code] = panel
        return panel

    def benchmark(self, domain_code: str) -> BenchmarkSpec:
        return self.get(domain_code).benchmark

    def snapshot(self) -> dict[str, Any]:
        return {
            code: {
                "resolver_kind": entry.resolver_kind,
                "dependencies": list(entry.dependencies),
                "benchmark": entry.benchmark.snapshot(),
                "description": entry.description,
            }
            for code, entry in self._entries.items()
        }


class ParameterRegistry(_StrictRegistry):
    def __init__(self) -> None:
        super().__init__("parameter_set")

    def register(self, parameter_set_id: str, params: Mapping[str, Any]) -> None:
        self._register(parameter_set_id, _jsonable(dict(params)))

    def resolve(self, parameter_set_id: str) -> dict[str, Any]:
        return dict(self.get(parameter_set_id))

    def snapshot(self) -> dict[str, Any]:
        return _jsonable(self._entries)


MetricCalculator = Callable[[pd.DataFrame, int], pd.Series]


@dataclass(frozen=True)
class MetricEntry:
    calculator: MetricCalculator
    input_kind: str
    direction: str
    min_periods: int
    scope: str


class MetricRegistry(_StrictRegistry):
    def __init__(self) -> None:
        super().__init__("metric")

    def register(
        self,
        metric_code: str,
        calculator: MetricCalculator,
        input_kind: str,
        direction: str,
        min_periods: int,
        scope: str = "daily_nav",
    ) -> None:
        if not callable(calculator):
            raise TypeError("metric calculator 必须可调用")
        if min_periods < 1:
            raise ValueError("metric min_periods 必须 >= 1")
        self._register(
            metric_code,
            MetricEntry(calculator, input_kind, direction, int(min_periods), scope),
        )

    def calculate(self, metric_code: str, inputs: pd.DataFrame, horizon: int) -> pd.Series:
        return self.get(metric_code).calculator(inputs, horizon)

    def snapshot(self) -> dict[str, Any]:
        return {
            code: {
                "calculator": entry.calculator.__name__,
                "input_kind": entry.input_kind,
                "direction": entry.direction,
                "min_periods": entry.min_periods,
                "scope": entry.scope,
            }
            for code, entry in self._entries.items()
        }


class AllocatorRegistry(_StrictRegistry):
    def __init__(self) -> None:
        super().__init__("allocator")

    def register(self, allocator_code: str, allocator: Callable[..., Any]) -> None:
        if not callable(allocator):
            raise TypeError("allocator 必须可调用")
        self._register(allocator_code, allocator)

    def snapshot(self) -> dict[str, Any]:
        return {code: {"allocator": allocator.__name__} for code, allocator in self._entries.items()}


factor_pools = FactorPoolRegistry()
domains = DomainRegistry()
parameter_sets = ParameterRegistry()
metrics = MetricRegistry()
allocators = AllocatorRegistry()


def _resolve_all_factor_current_v1() -> tuple[str, ...]:
    """返回导入时已由 StateIndex 与标准结果存在性校验的冻结池。"""
    return FACTOR_POOL_CODES


def _matrix_membership(matrix_name: str) -> MembershipResolver:
    def resolver(
        registry: DomainRegistry,
        adapter: MatrixAdapter,
        calendar: pd.DatetimeIndex,
        cache: dict[str, pd.DataFrame],
    ) -> pd.DataFrame:
        del registry, cache
        return adapter.load_state_panel(matrix_name, calendar=calendar)

    resolver.__name__ = f"matrix_membership__{matrix_name}"
    return resolver


def _union_membership(*domain_codes: str) -> MembershipResolver:
    dependencies = tuple(domain_codes)

    def resolver(
        registry: DomainRegistry,
        adapter: MatrixAdapter,
        calendar: pd.DatetimeIndex,
        cache: dict[str, pd.DataFrame],
    ) -> pd.DataFrame:
        panels = [registry.resolve(code, adapter, calendar, cache) for code in dependencies]
        columns = sorted(set().union(*(set(panel.columns) for panel in panels)))
        merged = pd.DataFrame(0.0, index=calendar, columns=columns, dtype="float32")
        for panel in panels:
            merged = merged.add(panel.reindex(columns=columns, fill_value=0.0))
        return (merged > 0.0).astype("float32")

    resolver.__name__ = "union_membership__" + "__".join(dependencies)
    return resolver


def adaptive_group_count(n: int) -> int:
    """SPEC A5：N<100→5，100≤N≤1000→10，N>1000→20。"""
    if n < 0:
        raise ValueError("domain size N 不能为负")
    if n < 100:
        return 5
    if n > 1000:
        return 20
    return 10


def _required(inputs: pd.DataFrame, column: str) -> pd.Series:
    if column not in inputs:
        raise KeyError(f"指标输入缺列: {column}")
    return pd.to_numeric(inputs[column], errors="coerce").astype(float)


def _metric_window_return(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    nav = _required(inputs, "excess_nav")
    return nav / nav.shift(horizon) - 1.0


def _metric_annualized_return(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    ret = _required(inputs, "excess_return")
    total = (1.0 + ret).rolling(horizon, min_periods=horizon).apply(np.prod, raw=True)
    return total.pow(252.0 / horizon) - 1.0


def _metric_sharpe(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    ret = _required(inputs, "excess_return")
    roll = ret.rolling(horizon, min_periods=horizon)
    std = roll.std(ddof=1).replace(0.0, np.nan)
    return roll.mean() / std * math.sqrt(252.0)


def _rolling_max_drawdown(nav: pd.Series, horizon: int) -> pd.Series:
    def calc(values: np.ndarray) -> float:
        if not np.isfinite(values).all() or len(values) == 0:
            return np.nan
        peaks = np.maximum.accumulate(values)
        if np.any(peaks <= 0.0):
            return np.nan
        return float(abs(np.min(values / peaks - 1.0)))

    return nav.rolling(horizon, min_periods=horizon).apply(calc, raw=True)


def _metric_calmar(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    annualized = _metric_annualized_return(inputs, horizon)
    drawdown = _rolling_max_drawdown(_required(inputs, "excess_nav"), horizon)
    return annualized / drawdown.where(drawdown >= 1e-4)


def _metric_volatility(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    ret = _required(inputs, "excess_return")
    return ret.rolling(horizon, min_periods=horizon).std(ddof=1) * math.sqrt(252.0)


def _metric_max_drawdown(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    return _rolling_max_drawdown(_required(inputs, "excess_nav"), horizon)


def _metric_bias(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    nav = _required(inputs, "excess_nav")
    mean = nav.rolling(horizon, min_periods=horizon).mean()
    return nav / mean - 1.0


def _metric_trend_slope_t(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    log_nav = np.log(_required(inputs, "excess_nav").where(lambda x: x > 0.0))

    def calc(values: np.ndarray) -> float:
        if len(values) < 3 or not np.isfinite(values).all():
            return np.nan
        x = np.arange(len(values), dtype=float)
        x = x - x.mean()
        y = values - values.mean()
        denom = float(np.dot(x, x))
        if denom <= 0.0:
            return np.nan
        slope = float(np.dot(x, y) / denom)
        residual = y - slope * x
        sigma2 = float(np.dot(residual, residual) / (len(values) - 2))
        standard_error = math.sqrt(max(sigma2, 0.0) / denom)
        return slope / standard_error if standard_error > 0.0 else np.nan

    return log_nav.rolling(horizon, min_periods=horizon).apply(calc, raw=True)


def _metric_new_high_distance(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    nav = _required(inputs, "excess_nav")
    rolling_high = nav.rolling(horizon, min_periods=horizon).max()
    return nav / rolling_high - 1.0


def _metric_domain_ic(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    """周期 IC 原序列；horizon 仅满足统一 calculator 协议。"""
    del horizon
    return _required(inputs, "raw_ic")


def _metric_peer_score_spearman_mean(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    peer_mean = _required(inputs, "peer_score_spearman")
    return peer_mean.rolling(horizon, min_periods=horizon).mean()


def _metric_holding_stock_factor(inputs: pd.DataFrame, horizon: int) -> pd.Series:
    """daily_holdings 注册协议占位；正式计算由股票层批量 runner 完成。"""
    del horizon
    return _required(inputs, "holding_stock_factor")


def build_metric_cube(
    inputs: pd.DataFrame,
    active: pd.Series,
    *,
    horizons: Sequence[int] = (5, 10, 20, 60, 120),
    factor_code: str = "",
    domain_code: str = "",
    rebalance_frequency: str = "",
    selected_side: str = "",
    return_basis: str = "net_index_excess",
) -> pd.DataFrame:
    """用已实现收益构建 date×horizon×metric 长表。

    ``active`` 必须与收益同日；任一窗口内存在 inactive，则该窗口全部指标为
    NaN。函数不构造未来标签，也不进行 allocator 选择。
    """
    if not isinstance(inputs.index, pd.DatetimeIndex):
        raise TypeError("metric inputs index 必须是 DatetimeIndex")
    frame = inputs.sort_index().copy()
    active_series = active.reindex(frame.index).fillna(False).astype(bool)
    records: list[pd.DataFrame] = []
    for horizon_raw in horizons:
        horizon = int(horizon_raw)
        if horizon < 1:
            raise ValueError("metric horizon 必须 >= 1")
        full_window_active = active_series.astype(int).rolling(horizon, min_periods=horizon).sum().eq(horizon)
        for metric_code in metrics.keys():
            entry: MetricEntry = metrics.get(metric_code)
            if entry.scope != "daily_nav":
                continue
            values = entry.calculator(frame, horizon)
            min_periods = min(horizon, max(1, entry.min_periods))
            enough = active_series.astype(int).rolling(min_periods, min_periods=min_periods).sum().ge(min_periods)
            values = values.where(full_window_active & enough)
            records.append(
                pd.DataFrame(
                    {
                        "date": frame.index,
                        "factor": factor_code,
                        "domain": domain_code,
                        "rebalance_frequency": rebalance_frequency,
                        "selected_side": selected_side,
                        "horizon": horizon,
                        "metric": metric_code,
                        "return_basis": return_basis,
                        "value": values.to_numpy(),
                    }
                )
            )
    if not records:
        return pd.DataFrame(
            columns=[
                "date",
                "factor",
                "domain",
                "rebalance_frequency",
                "selected_side",
                "horizon",
                "metric",
                "return_basis",
                "value",
            ]
        )
    return pd.concat(records, ignore_index=True)


def _register_v1() -> None:
    factor_pools.register(
        FACTOR_POOL_ID,
        _resolve_all_factor_current_v1,
        description="281 registered non-other standard factors plus 28 current AI stock-axis factors",
    )

    matrix_domains = (
        (
            "csi300",
            "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member",
            "000300.XSHG",
        ),
        (
            "csi500",
            "ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member",
            "000905.XSHG",
        ),
        (
            "csi1000",
            "ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member",
            "000852.XSHG",
        ),
    )
    for code, matrix_name, official_benchmark in matrix_domains:
        domains.register(
            code,
            _matrix_membership(matrix_name),
            BenchmarkSpec(
                kind="official_index",
                components=(official_benchmark,),
                name=code,
            ),
            resolver_kind="matrix",
            dependencies=(matrix_name,),
            description=f"{code} PIT index membership",
        )
    domains.register(
        "csi800",
        _union_membership("csi300", "csi500"),
        BenchmarkSpec(
            kind="official_index",
            components=("000906.XSHG",),
            name="中证800",
        ),
        resolver_kind="union",
        dependencies=("csi300", "csi500"),
        description="csi300 union csi500",
    )
    domains.register(
        "csi1800",
        _union_membership("csi300", "csi500", "csi1000"),
        BenchmarkSpec(
            kind="free_float_composite",
            components=("000906.XSHG", "000852.XSHG"),
            name="中证1800组合域指数",
            weight_matrix=INDEX_FREE_FLOAT_MV_MATRIX,
            weight_lag=1,
        ),
        resolver_kind="union",
        dependencies=("csi300", "csi500", "csi1000"),
        description="csi300 union csi500 union csi1000",
    )

    parameter_sets.register(
        PARAMETER_SET_ID,
        {
            "domain_set_id": DOMAIN_SET_ID,
            "domain_codes": DOMAIN_CODES,
            "group_policy": "adaptive_5_10_20",
            "candidate_sides": CANDIDATE_SIDES,
            "rebalance_frequencies": REBALANCE_FREQUENCIES,
            "cross_section_coverage_policy": "diagnostic_only",
            "min_valid_score_policy": "disjoint_extremes_2k",
            "factor_score_policy": "exact_date_retry_next_trade_day_no_ffill",
            "start_date_policy": "dynamic_factor_first_value",
            "missing_signal_defer": "retry_daily_within_cycle_then_t_plus_1_close",
            "score_standardization": "domain_cross_section_zscore_ddof0",
            "temporal_metric_validity": "full_window_active",
            "execution_lag": 1,
            "execution_price": "close",
            "stock_weighting": "equal_weight",
            "domain_benchmark_policy": "official_or_free_float_composite",
            "benchmark_weight_lag": 1,
            "primary_return_basis": "net_index_excess",
            "metric_set_id": METRIC_SET_ID,
            "metric_horizons": (5, 10, 20, 60, 120),
            "single_side_cost": 0.0015,
            "volume_limit_pct": 0.05,
            "slippage_bps": 5.0,
            "signal_abnormal_filter": ("st", "suspended"),
            "suspension_defer": "retry_daily_latest_signal",
            "long_direction_selection": "higher_full_sample_after_cost_nav",
            "ic_holding_interval": "execution_close_to_next_execution_close",
            "end_date_policy": END_DATE_POLICY,
        },
    )

    metric_specs = (
        ("window_return", _metric_window_return, "excess_nav", "higher", 1),
        ("sharpe", _metric_sharpe, "excess_return", "higher", 5),
        ("calmar", _metric_calmar, "excess_nav", "higher", 5),
        ("volatility", _metric_volatility, "excess_return", "lower", 5),
        (
            "max_drawdown_abs",
            _metric_max_drawdown,
            "excess_nav",
            "lower",
            5,
        ),
        ("bias", _metric_bias, "excess_nav", "state", 1),
        ("trend_slope_t", _metric_trend_slope_t, "excess_nav", "higher", 10),
        (
            "new_high_distance",
            _metric_new_high_distance,
            "excess_nav",
            "higher",
            1,
        ),
        (
            "domain_ic",
            _metric_domain_ic,
            "period_ic",
            "higher",
            3,
            "period_series",
        ),
        (
            "peer_score_spearman_mean",
            _metric_peer_score_spearman_mean,
            "peer_score_spearman",
            "state",
            3,
            "daily_cross_section",
        ),
    )
    for spec in metric_specs:
        metrics.register(*spec)
    for definition in HOLDING_METRIC_DEFINITIONS:
        metrics.register(
            definition.code,
            _metric_holding_stock_factor,
            definition.input_kind,
            definition.direction,
            min(HOLDING_METRIC_MIN_PERIODS.values()),
            "daily_holdings",
        )


_register_v1()


def build_registry_snapshot(pool_id: str = FACTOR_POOL_ID) -> dict[str, Any]:
    """返回可回放的五类注册快照及内容哈希。"""
    resolved_pool = factor_pools.resolve(pool_id)
    entities = {
        str(item["entity_code"]): item
        for item in list_entities(
            entity_type="factor_standard",
            lifecycle_state="registered",
            active_only=True,
        )
    }
    factor_metadata = [
        {
            "factor_code": code,
            "category": str(entities[code].get("category") or ""),
            "source_subpool": "current_ai" if code in CURRENT_AI_FACTOR_CODES else "non_other",
            "score_path": str(_factor_result_path_from_entity(entities[code])),
        }
        for code in resolved_pool
    ]
    non_other_codes = tuple(item["factor_code"] for item in factor_metadata if item["source_subpool"] == "non_other")
    snapshot: dict[str, Any] = {
        "factor_pools": factor_pools.snapshot(),
        "active_factor_pool_id": pool_id,
        "active_factor_codes": list(resolved_pool),
        "factor_metadata": factor_metadata,
        "factor_pool_audit": {
            "non_other_count": len(non_other_codes),
            "current_ai_count": len(CURRENT_AI_FACTOR_CODES),
            "combined_count": len(resolved_pool),
            "declared_non_other_sha256": DECLARED_NON_OTHER_SHA256,
            "declared_current_ai_sha256": DECLARED_CURRENT_AI_SHA256,
            "declared_combined_sha256": DECLARED_COMBINED_SHA256,
            "canonical_hash_method": "sha256(json.dumps(sorted(codes),ensure_ascii=False,separators=(',',':')))",
            "canonical_non_other_sha256": _canonical_code_sha256(non_other_codes),
            "canonical_current_ai_sha256": _canonical_code_sha256(CURRENT_AI_FACTOR_CODES),
            "canonical_combined_sha256": _canonical_code_sha256(resolved_pool),
        },
        "domains": domains.snapshot(),
        "parameter_sets": parameter_sets.snapshot(),
        "metrics": metrics.snapshot(),
        "allocators": allocators.snapshot(),
    }
    encoded = json.dumps(_jsonable(snapshot), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    snapshot["registry_snapshot_id"] = hashlib.sha256(encoded).hexdigest()[:16]
    return snapshot


def build_holding_market_metric_artifact(
    round_dir: str | Path,
    *,
    horizons: Sequence[int] = HOLDING_METRIC_HORIZONS,
) -> dict[str, Any]:
    """增量生成持仓市场指标，并把本版指标注册快照原子写回 round。"""
    round_path = Path(round_dir)
    manifest = _build_holding_market_metric_artifact(round_path, horizons=horizons)
    snapshot = build_registry_snapshot()
    registry_path = round_path / "results" / "registry_snapshot.json"
    registry_tmp = registry_path.with_suffix(registry_path.suffix + ".tmp")
    registry_tmp.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    registry_tmp.replace(registry_path)
    manifest["registry_snapshot_id"] = snapshot["registry_snapshot_id"]
    manifest_path = round_path / "results" / "holding_market_metrics_manifest.json"
    manifest_tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    manifest_tmp.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    manifest_tmp.replace(manifest_path)
    return manifest


def _factor_score_path(factor_code: str) -> Path:
    entity = get_entity(
        "factor_standard",
        factor_code,
        with_deps=False,
        with_artifacts=False,
        with_cache=False,
        active_only=True,
    )
    if entity is None:
        raise FileNotFoundError(f"StateIndex 未找到 active factor: {factor_code}")
    if entity.get("lifecycle_state") != "registered":
        raise RuntimeError(f"factor 非 registered: {factor_code}={entity.get('lifecycle_state')}")
    source_path = Path(str(entity.get("source_path") or ""))
    if len(source_path.parts) < 2:
        raise ValueError(f"factor source_path 无法解析: {factor_code}={source_path}")
    factor_name = source_path.parent.name
    score_path = factor_result_root() / str(entity["category"]) / factor_name / "score.parquet"
    if not score_path.exists():
        raise FileNotFoundError(f"standard factor score 不存在: {score_path}")
    return score_path


def _factor_score_dates(factor_code: str) -> pd.DatetimeIndex:
    """只读 parquet 日期索引，确定 score 实际水位而不加载宽截面。"""
    import pyarrow.parquet as pq

    score_path = _factor_score_path(factor_code)
    parquet_file = pq.ParquetFile(score_path)
    date_column = next(
        (name for name in ("date", "__index_level_0__") if name in parquet_file.schema.names),
        None,
    )
    if date_column is None:
        raise ValueError(f"factor score 缺少日期索引列: {factor_code}")
    table = parquet_file.read(columns=[date_column])
    dates = pd.DatetimeIndex(pd.to_datetime(table.column(date_column).to_pandas()))
    dates = dates.normalize().sort_values().unique()
    if dates.empty:
        raise ValueError(f"factor score 日期轴为空: {factor_code}")
    return dates


def _period_end_dates(
    calendar: pd.DatetimeIndex,
    rebalance_frequency: str,
) -> pd.DatetimeIndex:
    dates = pd.DatetimeIndex(calendar).normalize().sort_values().unique()
    if rebalance_frequency == "weekly":
        periods = dates.to_period("W-FRI")
    elif rebalance_frequency == "monthly":
        periods = dates.to_period("M")
    else:
        raise ValueError(f"未知调仓频率: {rebalance_frequency}")
    return pd.DatetimeIndex(pd.Series(dates, index=dates).groupby(periods).max().tolist())


def infer_backtest_watermark(
    calendar: pd.DatetimeIndex,
    factor_dates: pd.DatetimeIndex,
    rebalance_frequency: str,
    *,
    market_data_watermark: str | pd.Timestamp | None = None,
) -> BacktestWatermark:
    """按最后可用周期信号，把已有持仓延续到下一周期末。"""
    dates = pd.DatetimeIndex(calendar).normalize().sort_values().unique()
    if len(dates) < 2:
        raise ValueError("动态截止日至少需要两个市场交易日")
    market_end = pd.Timestamp(market_data_watermark or dates[-1]).normalize()
    dates = dates[dates <= market_end]
    factor_index = pd.DatetimeIndex(factor_dates).normalize().sort_values().unique()
    if factor_index.empty:
        raise ValueError("factor 日期轴为空，无法推演回测截止日")

    period_ends = _period_end_dates(dates, rebalance_frequency)
    positions = {pd.Timestamp(date): idx for idx, date in enumerate(dates)}
    factor_date_set = set(factor_index)
    usable: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    for period_position, scheduled_raw in enumerate(period_ends):
        scheduled = pd.Timestamp(scheduled_raw).normalize()
        next_scheduled = (
            pd.Timestamp(period_ends[period_position + 1]).normalize()
            if period_position + 1 < len(period_ends)
            else None
        )
        candidates = dates[dates >= scheduled]
        if next_scheduled is not None:
            candidates = candidates[candidates < next_scheduled]
        effective = next(
            (
                pd.Timestamp(date).normalize()
                for date in candidates
                if pd.Timestamp(date).normalize() in factor_date_set
                and positions[pd.Timestamp(date).normalize()] + 1 < len(dates)
            ),
            None,
        )
        if effective is not None:
            usable.append((scheduled, effective))
    if not usable:
        raise ValueError(f"{rebalance_frequency} 找不到同时具备 score 与 T+1 交易日的信号日")
    first_scheduled, first_signal = usable[0]
    last_scheduled, last_signal = usable[-1]
    del first_scheduled
    period_position = int(period_ends.get_loc(last_scheduled))
    natural_end = (
        pd.Timestamp(period_ends[period_position + 1]).normalize()
        if period_position + 1 < len(period_ends)
        else market_end
    )
    effective_end = min(natural_end, market_end)
    reason = "market_data_watermark_cap" if effective_end == market_end else "factor_signal_cycle_cap"
    factor_first = pd.Timestamp(factor_index[0]).normalize()
    effective_start = max(pd.Timestamp(BACKTEST_START_DATE), factor_first)
    return BacktestWatermark(
        factor_first_value_date=factor_first,
        effective_start_date=effective_start,
        market_data_watermark=market_end,
        factor_value_watermark=pd.Timestamp(factor_index[-1]).normalize(),
        first_usable_signal_date=first_signal,
        last_usable_signal_date=last_signal,
        natural_cycle_end=natural_end,
        effective_end_date=effective_end,
        cutoff_reason=reason,
    )


def _domain_membership_matrices(domain_code: str) -> tuple[str, ...]:
    """递归展开 union 域依赖，返回实际成员 matrix。"""
    entry: DomainEntry = domains.get(domain_code)
    matrices: list[str] = []
    for dependency in entry.dependencies:
        if dependency in domains.keys():
            matrices.extend(_domain_membership_matrices(dependency))
        else:
            matrices.append(dependency)
    return tuple(dict.fromkeys(matrices))


def _latest_complete_component_date(
    adapter: MatrixAdapter,
    matrix_name: str,
    components: Sequence[str],
    *,
    start_date: str,
    upper_bound: pd.Timestamp,
) -> pd.Timestamp:
    panel = adapter.get_matrix(
        matrix_name,
        start=start_date,
        end=upper_bound.strftime("%Y-%m-%d"),
        universe=list(components),
        warn_stale=False,
    )
    columns = [component for component in components if component in panel.columns]
    if len(columns) != len(components):
        missing = sorted(set(components) - set(columns))
        raise ValueError(f"{matrix_name} 缺少目标指数列: {missing}")
    valid = panel.loc[:, columns].notna().all(axis=1)
    valid_dates = pd.DatetimeIndex(pd.to_datetime(panel.index[valid])).normalize()
    if valid_dates.empty:
        raise ValueError(f"{matrix_name} 目标指数在 {start_date} 后无共同有效日期")
    return pd.Timestamp(valid_dates.max()).normalize()


def _market_data_watermark(
    adapter: MatrixAdapter,
    domain_code: str,
    *,
    start_date: str = BACKTEST_START_DATE,
    matrix_watermark_cache: dict[str, pd.Timestamp] | None = None,
    component_watermark_cache: dict[tuple[Any, ...], pd.Timestamp] | None = None,
) -> pd.Timestamp:
    """取单 cell 所需日频市场依赖的共同最新有效交易日。"""
    benchmark = domains.benchmark(domain_code)
    matrix_names = list(STOCK_MARKET_WATERMARK_MATRICES)
    matrix_names.extend(_domain_membership_matrices(domain_code))
    matrix_names.append(benchmark.close_matrix)
    if benchmark.weight_matrix:
        matrix_names.append(benchmark.weight_matrix)

    watermark_cache = matrix_watermark_cache if matrix_watermark_cache is not None else {}
    component_cache = component_watermark_cache if component_watermark_cache is not None else {}
    watermarks: list[pd.Timestamp] = []
    for matrix_name in dict.fromkeys(matrix_names):
        if matrix_name not in watermark_cache:
            watermark = adapter.inspect(matrix_name, warn_stale=False).get("watermark")
            if not watermark:
                raise ValueError(f"market matrix 缺少 watermark: {matrix_name}")
            watermark_cache[matrix_name] = pd.Timestamp(watermark).normalize()
        watermarks.append(watermark_cache[matrix_name])
    upper_bound = min(watermarks)
    close_key = (
        benchmark.close_matrix,
        benchmark.components,
        start_date,
        upper_bound,
    )
    if close_key not in component_cache:
        component_cache[close_key] = _latest_complete_component_date(
            adapter,
            benchmark.close_matrix,
            benchmark.components,
            start_date=start_date,
            upper_bound=upper_bound,
        )
    component_dates = [component_cache[close_key]]
    if benchmark.weight_matrix:
        weight_key = (
            benchmark.weight_matrix,
            benchmark.components,
            start_date,
            upper_bound,
        )
        if weight_key not in component_cache:
            component_cache[weight_key] = _latest_complete_component_date(
                adapter,
                benchmark.weight_matrix,
                benchmark.components,
                start_date=start_date,
                upper_bound=upper_bound,
            )
        component_dates.append(component_cache[weight_key])
    return min([upper_bound, *component_dates])


def resolve_strategy_backtest_windows(
    *,
    strategy_classes: Sequence[type[Strategy]],
    spec_path: str | Path,
) -> dict[str, dict[str, str]]:
    """批量回测钩子：一次解析全部 cell 的市场与因子水位。"""
    del spec_path
    adapter = MatrixAdapter()
    market_by_domain: dict[str, pd.Timestamp] = {}
    calendar_by_market: dict[pd.Timestamp, pd.DatetimeIndex] = {}
    factor_dates_by_code: dict[str, pd.DatetimeIndex] = {}
    watermark_by_key: dict[tuple[str, str, str], BacktestWatermark] = {}
    matrix_watermark_cache: dict[str, pd.Timestamp] = {}
    component_watermark_cache: dict[tuple[Any, ...], pd.Timestamp] = {}
    windows: dict[str, dict[str, str]] = {}

    for strategy_class in strategy_classes:
        factor_code = str(strategy_class.factor_code)
        domain_code = str(strategy_class.domain_code)
        frequency = str(strategy_class.rebalance_frequency)
        if domain_code not in market_by_domain:
            market_by_domain[domain_code] = _market_data_watermark(
                adapter,
                domain_code,
                matrix_watermark_cache=matrix_watermark_cache,
                component_watermark_cache=component_watermark_cache,
            )
        market_end = market_by_domain[domain_code]
        if market_end not in calendar_by_market:
            calendar_by_market[market_end] = _trading_calendar(
                adapter,
                BACKTEST_START_DATE,
                market_end.strftime("%Y-%m-%d"),
            )
        if factor_code not in factor_dates_by_code:
            factor_dates_by_code[factor_code] = _factor_score_dates(factor_code)
        key = (factor_code, domain_code, frequency)
        if key not in watermark_by_key:
            watermark_by_key[key] = infer_backtest_watermark(
                calendar_by_market[market_end],
                factor_dates_by_code[factor_code],
                frequency,
                market_data_watermark=market_end,
            )
        resolved = watermark_by_key[key].as_dict()
        strategy_class._resolved_backtest_window = dict(resolved)
        windows[str(strategy_class.strategy_code)] = resolved
    return windows


def _load_factor_score(
    factor_code: str,
    calendar: pd.DatetimeIndex,
    universe: Sequence[str],
) -> tuple[pd.DataFrame, bool]:
    """仅读 standard raw score；日期 exact reindex，绝不前填。"""
    score_path = _factor_score_path(factor_code)
    try:
        import pyarrow.parquet as pq

        available = set(pq.ParquetFile(score_path).schema.names)
        columns = sorted(symbol for symbol in set(universe) if symbol in available and STOCK_OBID_RE.fullmatch(symbol))
        if not columns:
            return pd.DataFrame(index=calendar), False
        score = pd.read_parquet(score_path, columns=columns)
    except ImportError:
        score = pd.read_parquet(score_path)
        columns = sorted(
            symbol for symbol in set(universe).intersection(score.columns) if STOCK_OBID_RE.fullmatch(str(symbol))
        )
        if not columns:
            return pd.DataFrame(index=calendar), False
        score = score.loc[:, columns]

    score.index = pd.to_datetime(score.index).normalize()
    if score.index.duplicated().any():
        raise ValueError(f"factor score 日期重复: {factor_code}")
    score = score.sort_index().reindex(calendar)
    return score, True


def _trading_calendar(adapter: MatrixAdapter, start_date: str, end_date: str) -> pd.DatetimeIndex:
    panel = adapter.load_panel(
        TRADING_CALENDAR_MATRIX,
        start=start_date,
        end=end_date,
    )
    if panel.empty:
        raise ValueError(f"交易日历为空: {start_date}~{end_date}")
    is_open = panel.max(axis=1).fillna(0.0) > 0.5
    calendar = pd.DatetimeIndex(panel.index[is_open]).normalize().sort_values().unique()
    if len(calendar) < 2:
        raise ValueError("T+1 策略至少需要两个交易日")
    return calendar


def _domain_state_panels(
    adapter: MatrixAdapter,
    calendar: pd.DatetimeIndex,
    domain_code: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    membership = domains.resolve(domain_code, adapter, calendar)
    st = adapter.load_panel(
        ST_MATRIX,
        calendar=calendar,
        universe=list(membership.columns),
    )
    st = st.reindex(index=calendar, columns=membership.columns).fillna(0.0)
    suspended = adapter.load_panel(
        SUSPENDED_MATRIX,
        calendar=calendar,
        universe=list(membership.columns),
    )
    suspended = suspended.reindex(index=calendar, columns=membership.columns).fillna(0.0)
    eligible = ((membership > 0.5) & ~(st > 0.5) & ~(suspended > 0.5)).astype("float32")
    return eligible, (suspended > 0.5)


def _eligible_domain_panel(
    adapter: MatrixAdapter,
    calendar: pd.DatetimeIndex,
    domain_code: str,
) -> pd.DataFrame:
    """兼容测试与研究调用的 eligible-only 入口。"""
    eligible, _ = _domain_state_panels(adapter, calendar, domain_code)
    return eligible


def build_rebalance_schedule(
    calendar: pd.DatetimeIndex,
    rebalance_frequency: str,
) -> pd.DataFrame:
    """按交易日历生成周末/月末信号及下一交易日收盘执行日。"""
    dates = pd.DatetimeIndex(calendar).normalize().sort_values().unique()
    signal_dates = _period_end_dates(dates, rebalance_frequency)
    positions = {pd.Timestamp(date): idx for idx, date in enumerate(dates)}
    rows: list[dict[str, Any]] = []
    for signal_date_raw in signal_dates:
        signal_date = pd.Timestamp(signal_date_raw).normalize()
        position = positions[signal_date]
        if position + 1 >= len(dates):
            continue
        rows.append(
            {
                "rebalance_frequency": rebalance_frequency,
                "signal_date": signal_date,
                "execution_date": pd.Timestamp(dates[position + 1]).normalize(),
            }
        )
    schedule = pd.DataFrame(rows)
    if schedule.empty:
        return pd.DataFrame(
            columns=[
                "rebalance_frequency",
                "signal_date",
                "execution_date",
                "next_execution_date",
            ]
        )
    schedule["next_execution_date"] = schedule["execution_date"].shift(-1)
    return schedule


def _standardize_domain_score(score: pd.Series) -> pd.Series | None:
    """域内当期 z-score；总体标准差为 0 时拒绝生成信号。"""
    valid = pd.to_numeric(score, errors="coerce").dropna().sort_index()
    if len(valid) < 2:
        return None
    mean = float(valid.mean())
    std = float(valid.std(ddof=0))
    if not math.isfinite(mean) or not math.isfinite(std) or std <= 0.0:
        return None
    standardized = (valid - mean) / std
    if not np.isfinite(standardized.to_numpy(dtype=float)).all():
        return None
    return standardized


def _build_factor_targets(
    factor_code: str,
    domain_code: str,
    rebalance_frequency: str,
    calendar: pd.DatetimeIndex,
    eligible_domain: pd.DataFrame,
    params: Mapping[str, Any],
    *,
    prepared_score: pd.DataFrame | None = None,
    prepared_stock_axis: bool | None = None,
) -> tuple[
    dict[str, dict[pd.Timestamp, dict[str, float]]],
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
    bool,
    pd.DataFrame,
]:
    if params.get("cross_section_coverage_policy") != "diagnostic_only":
        raise ValueError("覆盖率策略必须为 diagnostic_only")
    if params.get("min_valid_score_policy") != "disjoint_extremes_2k":
        raise ValueError("有效分数资格策略必须为 disjoint_extremes_2k")
    if params.get("factor_score_policy") != "exact_date_retry_next_trade_day_no_ffill":
        raise ValueError("因子日期策略必须为 exact_date_retry_next_trade_day_no_ffill")
    if params.get("missing_signal_defer") != "retry_daily_within_cycle_then_t_plus_1_close":
        raise ValueError("缺失信号调度必须保持周期内逐日重试并于 D+1 close 成交")
    if prepared_score is None:
        score, stock_axis = _load_factor_score(
            factor_code,
            calendar,
            eligible_domain.columns,
        )
    else:
        if prepared_stock_axis is None:
            raise ValueError("prepared_score 必须同时声明 prepared_stock_axis")
        score = prepared_score.reindex(index=calendar, columns=eligible_domain.columns)
        stock_axis = bool(prepared_stock_axis)
    nominal_schedule = build_rebalance_schedule(calendar, rebalance_frequency)
    target_maps: dict[str, dict[pd.Timestamp, dict[str, float]]] = {side: {} for side in CANDIDATE_SIDES}
    eligibility_rows: list[dict[str, Any]] = []
    holding_rows: list[dict[str, Any]] = []
    resolved_schedule_rows: list[dict[str, Any]] = []
    calendar_dates = pd.DatetimeIndex(calendar).normalize().sort_values().unique()
    calendar_positions = {pd.Timestamp(date): idx for idx, date in enumerate(calendar_dates)}
    cell_start_date = pd.Timestamp(params.get("cell_start_date") or calendar_dates[0]).normalize()

    for schedule_position, row in enumerate(nominal_schedule.itertuples(index=False)):
        scheduled_signal_date = pd.Timestamp(row.signal_date).normalize()
        next_scheduled_signal_date = (
            pd.Timestamp(nominal_schedule.iloc[schedule_position + 1]["signal_date"]).normalize()
            if schedule_position + 1 < len(nominal_schedule)
            else None
        )
        if next_scheduled_signal_date is not None and next_scheduled_signal_date <= cell_start_date:
            continue
        signal_date = scheduled_signal_date
        forms_signal = True
        if stock_axis:
            candidates = calendar_dates[calendar_dates >= max(scheduled_signal_date, cell_start_date)]
            if next_scheduled_signal_date is not None:
                candidates = candidates[candidates < next_scheduled_signal_date]
            candidates = pd.DatetimeIndex(
                [date for date in candidates if calendar_positions[pd.Timestamp(date)] + 1 < len(calendar_dates)]
            )
            available = [date for date in candidates if bool(score.loc[date].notna().any())]
            if available:
                signal_date = pd.Timestamp(available[0]).normalize()
            else:
                forms_signal = False
        if forms_signal:
            execution_date = pd.Timestamp(calendar_dates[calendar_positions[signal_date] + 1]).normalize()
        else:
            execution_date = pd.Timestamp(row.execution_date).normalize()
        delay_trading_days = int(calendar_positions[signal_date] - calendar_positions[scheduled_signal_date])
        member_mask = eligible_domain.loc[signal_date] > 0.5
        members = sorted(eligible_domain.columns[member_mask])
        n = len(members)
        coverage = np.nan
        valid_score_count = 0
        minimum_valid_score_count = 0
        active = False
        reason = "empty_domain"
        side_targets: dict[str, dict[str, float]] = {side: {} for side in CANDIDATE_SIDES}

        if not forms_signal:
            reason = "deferred_signal_unresolved"
        elif n > 0 and stock_axis:
            signal_score = score.loc[signal_date].reindex(members)
            valid_score_count = int(signal_score.notna().sum())
            coverage = float(valid_score_count / n)
            group_count = adaptive_group_count(n)
            candidate_count = int(math.ceil(n / group_count))
            minimum_valid_score_count = 2 * candidate_count
            if valid_score_count >= minimum_valid_score_count:
                standardized = _standardize_domain_score(signal_score)
                if standardized is not None:
                    ranked = standardized.sort_values(ascending=False, kind="mergesort")
                    selected_by_side = {
                        "top": list(ranked.iloc[:candidate_count].index),
                        "bottom": list(ranked.iloc[-candidate_count:].index),
                    }
                    for side, selected in selected_by_side.items():
                        weight = 1.0 / len(selected)
                        side_targets[side] = {symbol: weight for symbol in selected}
                    active = True
                    reason = "active_delayed" if delay_trading_days else "active"
                else:
                    reason = "constant_or_invalid_score"
            elif valid_score_count == 0:
                reason = "no_domain_scores"
            else:
                reason = "insufficient_valid_scores_for_disjoint_groups"
        elif n > 0:
            reason = "factor_axis_not_cn_stock"

        if forms_signal:
            for side in CANDIDATE_SIDES:
                target_maps[side][execution_date] = side_targets[side]
        eligibility_rows.append(
            {
                "scheduled_signal_date": scheduled_signal_date,
                "signal_date": signal_date,
                "execution_date": execution_date,
                "signal_delay_trading_days": delay_trading_days,
                "forms_signal": forms_signal,
                "factor": factor_code,
                "domain": domain_code,
                "rebalance_frequency": rebalance_frequency,
                "active": active,
                "coverage": coverage,
                "valid_score_count": valid_score_count,
                "minimum_valid_score_count": minimum_valid_score_count,
                "domain_size": n,
                "group_count": adaptive_group_count(n) if n else np.nan,
                "candidate_count": len(side_targets["top"]),
                "reason": reason,
            }
        )
        for side in CANDIDATE_SIDES:
            holding_rows.extend(
                {
                    "signal_date": signal_date,
                    "execution_date": execution_date,
                    "factor": factor_code,
                    "domain": domain_code,
                    "rebalance_frequency": rebalance_frequency,
                    "candidate_side": side,
                    "symbol": symbol,
                    "weight": weight,
                }
                for symbol, weight in side_targets[side].items()
            )
        resolved_schedule_rows.append(
            {
                "rebalance_frequency": rebalance_frequency,
                "scheduled_signal_date": scheduled_signal_date,
                "signal_date": signal_date,
                "execution_date": execution_date,
                "signal_delay_trading_days": delay_trading_days,
                "forms_signal": forms_signal,
            }
        )

    schedule = pd.DataFrame(resolved_schedule_rows)
    if schedule.empty:
        schedule = pd.DataFrame(
            columns=[
                "rebalance_frequency",
                "scheduled_signal_date",
                "signal_date",
                "execution_date",
                "signal_delay_trading_days",
                "forms_signal",
                "next_execution_date",
            ]
        )
    else:
        schedule["next_execution_date"] = pd.NaT
        signal_rows = schedule["forms_signal"].astype(bool)
        schedule.loc[signal_rows, "next_execution_date"] = (
            schedule.loc[signal_rows, "execution_date"].shift(-1).to_numpy()
        )

    return (
        target_maps,
        pd.DataFrame(eligibility_rows),
        pd.DataFrame(
            holding_rows,
            columns=[
                "signal_date",
                "execution_date",
                "factor",
                "domain",
                "rebalance_frequency",
                "candidate_side",
                "symbol",
                "weight",
            ],
        ),
        score,
        stock_axis,
        schedule,
    )


def _pearson_correlation(left: np.ndarray, right: np.ndarray) -> float:
    if len(left) < 3 or len(right) != len(left):
        return np.nan
    left_std = float(np.std(left, ddof=1))
    right_std = float(np.std(right, ddof=1))
    if left_std <= 0.0 or right_std <= 0.0:
        return np.nan
    return float(np.corrcoef(left, right)[0, 1])


def _build_period_ic(
    adapter: MatrixAdapter,
    calendar: pd.DatetimeIndex,
    eligible_domain: pd.DataFrame,
    score: pd.DataFrame,
    stock_axis: bool,
    eligibility: pd.DataFrame,
    schedule: pd.DataFrame,
    *,
    prepared_close_adj: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """计算执行日 close 到下次执行日 close 的域内 Pearson IC。"""
    columns = list(eligible_domain.columns)
    if prepared_close_adj is None:
        close_adj = adapter.load_panel(
            STOCK_CLOSE_ADJ_MATRIX,
            calendar=calendar,
            universe=columns,
        ).reindex(index=calendar, columns=columns)
    else:
        close_adj = prepared_close_adj.reindex(index=calendar, columns=columns)
    active_by_signal = eligibility.set_index("signal_date")
    rows: list[dict[str, Any]] = []
    signal_schedule = schedule
    if "forms_signal" in signal_schedule.columns:
        signal_schedule = signal_schedule.loc[signal_schedule["forms_signal"].astype(bool)]
    for row in signal_schedule.itertuples(index=False):
        signal_date = pd.Timestamp(row.signal_date).normalize()
        execution_date = pd.Timestamp(row.execution_date).normalize()
        next_execution_raw = row.next_execution_date
        state = active_by_signal.loc[signal_date]
        next_execution_date = pd.Timestamp(next_execution_raw).normalize() if pd.notna(next_execution_raw) else pd.NaT
        raw_ic = np.nan
        observations = 0
        if stock_axis and columns and bool(state["active"]) and pd.notna(next_execution_date):
            member_mask = eligible_domain.loc[signal_date].gt(0.5)
            member_columns = eligible_domain.columns[member_mask]
            standardized = _standardize_domain_score(score.loc[signal_date].reindex(member_columns))
            if standardized is not None:
                forward_return = close_adj.loc[next_execution_date].div(close_adj.loc[execution_date]).sub(1.0)
                pair = pd.concat(
                    [
                        standardized.rename("standardized_score"),
                        forward_return.reindex(standardized.index).rename("return"),
                    ],
                    axis=1,
                ).dropna()
                observations = len(pair)
                if observations >= 3:
                    raw_ic = _pearson_correlation(
                        pair["standardized_score"].to_numpy(dtype=float),
                        pair["return"].to_numpy(dtype=float),
                    )
        rows.append(
            {
                "signal_date": signal_date,
                "execution_date": execution_date,
                "next_execution_date": next_execution_date,
                "factor": str(state["factor"]),
                "domain": str(state["domain"]),
                "rebalance_frequency": str(state["rebalance_frequency"]),
                "raw_ic": raw_ic,
                "observations": observations,
            }
        )
    return pd.DataFrame(rows)


def build_peer_score_spearman_cube(
    score_by_factor: Mapping[str, pd.DataFrame],
    eligible_domain: pd.DataFrame,
    *,
    domain_code: str,
    horizons: Sequence[int] = (5, 10, 20, 60, 120),
) -> pd.DataFrame:
    """构建目标因子与池内其他因子的逐日域内 Spearman 均值。

    每日先按 eligible 域过滤股票，再对每个因子独立做域内标准化和平均秩；
    因子两两相关只使用共同有效股票。输出的 h 日值要求最近 h 个交易日均有
    至少一个有效 peer，不把缺值日压缩掉。
    """
    dates = pd.DatetimeIndex(eligible_domain.index).normalize().sort_values().unique()
    factors = tuple(str(code) for code in score_by_factor)
    if not factors:
        raise ValueError("Spearman 因子池不能为空")
    if len(factors) != len(set(factors)):
        raise ValueError("Spearman 因子池存在重复 code")
    columns = pd.Index(eligible_domain.columns)
    aligned_scores = {
        factor: frame.reindex(index=dates, columns=columns)
        for factor, frame in score_by_factor.items()
    }
    daily_peer_mean = pd.DataFrame(np.nan, index=dates, columns=factors, dtype=float)

    for date in dates:
        member_mask = eligible_domain.loc[date].reindex(columns).fillna(0.0).gt(0.5)
        members = columns[member_mask.to_numpy()]
        if len(members) < 3:
            continue
        cross_section = pd.DataFrame(
            {
                factor: pd.to_numeric(frame.loc[date, members], errors="coerce")
                for factor, frame in aligned_scores.items()
            },
            index=members,
        )
        means = cross_section.mean(axis=0, skipna=True)
        stds = cross_section.std(axis=0, skipna=True, ddof=0).replace(0.0, np.nan)
        standardized = cross_section.sub(means, axis=1).div(stds, axis=1)
        ranked = standardized.rank(axis=0, method="average", na_option="keep")
        correlations = ranked.corr(method="pearson", min_periods=3)
        if correlations.empty:
            continue
        np.fill_diagonal(correlations.values, np.nan)
        peer_mean = correlations.mean(axis=1, skipna=True)
        valid_peer_count = correlations.notna().sum(axis=1)
        peer_mean = peer_mean.where(valid_peer_count.ge(1))
        daily_peer_mean.loc[date, peer_mean.index] = peer_mean.to_numpy(dtype=float)

    parts: list[pd.DataFrame] = []
    for horizon_raw in horizons:
        horizon = int(horizon_raw)
        if horizon < 1:
            raise ValueError("Spearman metric horizon 必须 >= 1")
        rolling = daily_peer_mean.rolling(horizon, min_periods=horizon).mean()
        part = (
            rolling.rename_axis("date")
            .reset_index()
            .melt(id_vars="date", var_name="factor", value_name="value")
        )
        part["domain"] = domain_code
        part["horizon"] = horizon
        part["metric"] = "peer_score_spearman_mean"
        part["return_basis"] = "score_cross_section"
        parts.append(
            part[
                [
                    "date",
                    "factor",
                    "domain",
                    "horizon",
                    "metric",
                    "return_basis",
                    "value",
                ]
            ]
        )
    return pd.concat(parts, ignore_index=True)


def _build_score_spearman_artifact(
    strategy_classes: Sequence[type[Strategy]],
    output_path: Path,
) -> int:
    """从 standard score 与域矩阵构建全池 Spearman 指标文件。"""
    import pyarrow as pa
    import pyarrow.parquet as pq

    market_end_by_domain: dict[str, pd.Timestamp] = {}
    for strategy_class in strategy_classes:
        domain_code = str(strategy_class.domain_code)
        resolved = dict(getattr(strategy_class, "_resolved_backtest_window", {}) or {})
        watermark = resolved.get("market_data_watermark")
        if watermark:
            value = pd.Timestamp(watermark).normalize()
            market_end_by_domain[domain_code] = max(
                value,
                market_end_by_domain.get(domain_code, value),
            )
    adapter = MatrixAdapter()
    for domain_code in DOMAIN_CODES:
        if domain_code not in market_end_by_domain:
            market_end_by_domain[domain_code] = _market_data_watermark(adapter, domain_code)

    global_end = max(market_end_by_domain.values())
    global_calendar = _trading_calendar(adapter, BACKTEST_START_DATE, global_end.strftime("%Y-%m-%d"))
    eligible_by_domain: dict[str, pd.DataFrame] = {}
    universe: set[str] = set()
    for domain_code in DOMAIN_CODES:
        domain_calendar = global_calendar[global_calendar <= market_end_by_domain[domain_code]]
        eligible, _ = _domain_state_panels(adapter, domain_calendar, domain_code)
        eligible_by_domain[domain_code] = eligible
        universe.update(str(symbol) for symbol in eligible.columns)

    score_by_factor: dict[str, pd.DataFrame] = {}
    for factor_code in FACTOR_POOL_CODES:
        score, stock_axis = _load_factor_score(factor_code, global_calendar, sorted(universe))
        if not stock_axis:
            raise ValueError(f"Spearman 指标发现非股票轴因子: {factor_code}")
        score_by_factor[factor_code] = score.astype("float32", copy=False)

    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    tmp_path.unlink(missing_ok=True)
    writer: pq.ParquetWriter | None = None
    row_count = 0
    try:
        for domain_code in DOMAIN_CODES:
            eligible = eligible_by_domain[domain_code]
            cube = build_peer_score_spearman_cube(
                score_by_factor,
                eligible,
                domain_code=domain_code,
            )
            table = pa.Table.from_pandas(cube, preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(tmp_path, table.schema)
            writer.write_table(table)
            row_count += len(cube)
    finally:
        if writer is not None:
            writer.close()
    if not tmp_path.exists():
        raise RuntimeError("Spearman 指标文件未写出")
    tmp_path.replace(output_path)
    return row_count


def factor_alias(factor_code: str) -> str:
    alias = factor_code.removeprefix("INTERNAL_AI_")
    alias = re.sub(r"[^A-Z0-9]+", "_", alias.upper()).strip("_")
    if not alias:
        raise ValueError(f"factor alias 为空: {factor_code}")
    return alias


class Strategy(StrategyBase):
    """通用单 cell 策略；默认 cell 仅用于 construct contract smoke。"""

    strategy_code = "FACTOR_DOMAIN_MONITOR_V1"
    strategy_name = "因子多域多头监控框架"
    author = "panyue"
    version = "0.7.0"
    category = "tool"
    market = "CN_STOCK"
    frequency = "D"
    description = "以可注册传统与current AI因子池、域、参数和指标构建多头监控立方体"
    origin = "tool_framework"
    tags = {
        "horizon": "W/M",
        "asset": "stock",
        "turnover": "mid",
        "domain": "csi300",
        "factor_pool": FACTOR_POOL_ID,
    }

    factor_pool_id = FACTOR_POOL_ID
    parameter_set_id = PARAMETER_SET_ID
    factor_code = FACTOR_POOL_CODES[0]
    domain_code = "csi300"
    rebalance_frequency = "weekly"
    candidate_side = "top"
    allow_constraint_trade_expansion = True
    benchmark_kind = "official_index"
    benchmark_code = "000300.XSHG"
    benchmark_name = "中证300"
    benchmark_field = INDEX_CLOSE_MATRIX
    benchmark_components = ("000300.XSHG",)
    benchmark_weight_field = ""
    benchmark_weight_lag = 0

    def prepare(self, context: dict) -> None:
        """预加载 PIT 域、异常状态和 standard score，生成周期候选目标。"""
        spec = context["spec_params"]
        resolved_window = dict(getattr(type(self), "_resolved_backtest_window", {}) or {})
        if not resolved_window.get("end_date"):
            raise ValueError("缺少动态回测窗口；必须先调用 resolve_strategy_backtest_windows")
        start_date = str(spec.get("start_date") or resolved_window.get("start_date") or BACKTEST_START_DATE)
        end_date = str(spec.get("end_date") or resolved_window["end_date"])
        if pd.Timestamp(end_date) > pd.Timestamp(resolved_window["end_date"]):
            raise ValueError(f"请求结束日 {end_date} 超过动态水位 {resolved_window['end_date']}")
        matrix_root = context.get("matrix_root") or ".data/matrix"
        adapter = MatrixAdapter(matrix_root)

        snapshot = build_registry_snapshot(self.factor_pool_id)
        pool_codes = tuple(snapshot["active_factor_codes"])
        if self.factor_code not in pool_codes:
            raise ValueError(f"factor 不在注册池: {self.factor_code}")
        if self.domain_code not in domains.keys():
            raise ValueError(f"domain 未注册: {self.domain_code}")
        if self.rebalance_frequency not in REBALANCE_FREQUENCIES:
            raise ValueError(f"调仓频率未注册: {self.rebalance_frequency}")
        if self.candidate_side not in CANDIDATE_SIDES:
            raise ValueError(f"候选侧未注册: {self.candidate_side}")

        params = dict(parameter_sets.resolve(self.parameter_set_id))
        params["cell_start_date"] = start_date
        calendar = _trading_calendar(adapter, BACKTEST_START_DATE, end_date)
        eligible_domain, suspended = _domain_state_panels(
            adapter,
            calendar,
            self.domain_code,
        )
        (
            target_maps,
            eligibility,
            holdings,
            score,
            stock_axis,
            schedule,
        ) = _build_factor_targets(
            self.factor_code,
            self.domain_code,
            self.rebalance_frequency,
            calendar,
            eligible_domain,
            params,
        )
        period_ic = _build_period_ic(
            adapter,
            calendar,
            eligible_domain,
            score,
            stock_axis,
            eligibility,
            schedule,
        )
        target_map = target_maps[self.candidate_side]
        holdings = holdings.loc[holdings["candidate_side"].eq(self.candidate_side)].reset_index(drop=True)

        self._registry_snapshot = snapshot
        self._registry_snapshot_id = str(snapshot["registry_snapshot_id"])
        self._target_map = target_map
        self._eligibility = eligibility
        self._holdings = holdings
        type(self)._research_frames = {
            "eligibility": eligibility,
            "sleeve_holdings": holdings,
            "period_ic": period_ic,
            "backtest_watermark": pd.DataFrame(
                [
                    {
                        "strategy_code": self.strategy_code,
                        "factor": self.factor_code,
                        "domain": self.domain_code,
                        "rebalance_frequency": self.rebalance_frequency,
                        **dict(getattr(type(self), "_resolved_backtest_window", {})),
                    }
                ]
            ),
        }
        self._calendar = calendar
        self._suspended_by_date = {
            pd.Timestamp(date).normalize(): set(suspended.columns[suspended.loc[date].fillna(False).astype(bool)])
            for date in calendar
            if suspended.loc[date].fillna(False).astype(bool).any()
        }
        self._universe_obids = sorted({symbol for targets in target_map.values() for symbol in targets})
        if not self._universe_obids:
            domain_members = sorted(
                symbol for symbol in eligible_domain.columns if eligible_domain[symbol].gt(0.5).any()
            )
            self._universe_obids = domain_members[:1]
        if not self._universe_obids:
            raise ValueError(f"{self.domain_code} 在 {start_date}~{end_date} 无成分")

    def init(self, context) -> None:
        """rqalpha 初始化；只注入 prepare 已冻结的状态。"""
        context.registry_snapshot_id = self._registry_snapshot_id
        context.factor_code = self.factor_code
        context.domain_code = self.domain_code
        context.rebalance_frequency = self.rebalance_frequency
        context.candidate_side = self.candidate_side
        context.target_map = self._target_map
        context.latest_targets = {}
        context.pending_buys = set()
        context.pending_sells = set()
        context.has_target = False

    def handle_bar(self, context, bar_dict) -> None:
        """执行最新周期目标，并逐日重试所有未达到目标的股票。"""
        trade_date = pd.Timestamp(context.now).normalize()
        scheduled_targets = context.target_map.get(trade_date)
        current = {
            symbol
            for symbol, position in context.portfolio.positions.items()
            if int(getattr(position, "quantity", 0)) > 0
        }
        if scheduled_targets is not None:
            context.latest_targets = dict(scheduled_targets)
            context.pending_sells = current - set(context.latest_targets)
            context.pending_buys = set(context.latest_targets)
            context.has_target = True
        if not context.has_target:
            return

        suspended_today = self._suspended_by_date.get(trade_date, set())
        relevant = current.union(context.latest_targets)
        instrument_valid = set(self.filter_tradable(relevant))
        executable = {
            symbol
            for symbol in instrument_valid
            if symbol not in suspended_today and self._has_valid_price(symbol, bar_dict)
        }

        context.pending_sells.intersection_update(current)
        submitted_sell = False
        for symbol in sorted(context.pending_sells & executable):
            desired = self._outside_sell_quantity(context, symbol)
            if desired == 0:
                context.pending_sells.discard(symbol)
                continue
            submitted = self._cap_submission(symbol, desired, context, bar_dict)
            if submitted == 0:
                continue
            order = order_shares(symbol, submitted)
            filled = int(getattr(order, "filled_quantity", 0)) if order is not None else 0
            if filled > 0:
                submitted_sell = True
            if self._order_completed(order, abs(desired)):
                context.pending_sells.discard(symbol)

        buy_symbols = set(context.pending_buys)
        if submitted_sell:
            buy_symbols.update(context.latest_targets)
        for symbol in sorted(buy_symbols & executable):
            desired = self._target_adjustment_quantity(
                context,
                symbol,
                float(context.latest_targets[symbol]),
                bar_dict,
            )
            if desired == 0:
                context.pending_buys.discard(symbol)
                continue
            submitted = self._cap_submission(symbol, desired, context, bar_dict)
            if submitted == 0:
                continue
            order_shares(symbol, submitted)

    @staticmethod
    def _position_state(context, symbol: str) -> tuple[int, int, float]:
        try:
            position = context.portfolio.positions[symbol]
        except (KeyError, TypeError):
            return 0, 0, 0.0
        quantity = max(int(getattr(position, "quantity", 0)), 0)
        closable = max(min(int(getattr(position, "closable", quantity)), quantity), 0)
        market_value = float(getattr(position, "market_value", 0.0) or 0.0)
        return quantity, closable, market_value

    @classmethod
    def _outside_sell_quantity(cls, context, symbol: str) -> int:
        quantity, closable, _ = cls._position_state(context, symbol)
        if closable <= 0:
            return 0
        return _round_order_quantity(symbol, -closable, full_liquidation=closable == quantity)

    @classmethod
    def _target_adjustment_quantity(cls, context, symbol: str, target_weight: float, bar_dict) -> int:
        price = float(getattr(bar_dict[symbol], "close", np.nan))
        if not math.isfinite(price) or price <= 0.0:
            return 0
        quantity, closable, market_value = cls._position_state(context, symbol)
        total_value = float(context.portfolio.total_value)
        delta_value = total_value * target_weight - market_value
        if delta_value > 0.0:
            cash = max(float(context.portfolio.cash), 0.0)
            buy_cash = min(delta_value, cash)
            amount = _round_order_quantity(symbol, math.floor(buy_cash / price))
            required = amount * price * (1.0 + SINGLE_SIDE_COST)
            while amount > 0 and required > buy_cash + 1e-8:
                amount = max(amount - ROUND_LOT, 0)
                amount = _round_order_quantity(symbol, amount)
                required = amount * price * (1.0 + SINGLE_SIDE_COST)
            return amount
        if delta_value < 0.0 and closable > 0:
            amount = max(math.trunc(delta_value / price), -closable)
            return _round_order_quantity(
                symbol,
                amount,
                full_liquidation=abs(amount) == quantity,
            )
        return 0

    @classmethod
    def _cap_submission(cls, symbol: str, desired: int, context, bar_dict) -> int:
        bar = bar_dict[symbol]
        cap = _daily_quantity_cap(symbol, float(getattr(bar, "volume", np.nan)))
        if cap <= 0:
            return 0
        if desired > 0:
            return _round_order_quantity(symbol, min(desired, cap))
        quantity, _, _ = cls._position_state(context, symbol)
        sell_amount = min(abs(desired), cap)
        return -_round_order_quantity(
            symbol,
            sell_amount,
            full_liquidation=sell_amount == quantity,
        )

    @staticmethod
    def _order_completed(order, desired_quantity: int) -> bool:
        if order is None or getattr(order, "status", None) != ORDER_STATUS.FILLED:
            return False
        return int(getattr(order, "filled_quantity", 0)) >= int(desired_quantity)

    @staticmethod
    def _has_valid_price(symbol: str, bar_dict) -> bool:
        try:
            bar = bar_dict[symbol]
        except (KeyError, TypeError):
            return False
        price = getattr(bar, "close", np.nan)
        return pd.notna(price) and float(price) > 0.0


def build_cell_strategy(
    factor_code: str,
    domain_code: str,
    rebalance_frequency: str,
    candidate_side: str,
) -> type[Strategy]:
    """构造独立 factor-domain-frequency-side 候选账户类。"""
    if factor_code not in FACTOR_POOL_CODES:
        raise ValueError(f"factor 不在 {FACTOR_POOL_ID}: {factor_code}")
    if domain_code not in domains.keys():
        raise ValueError(f"domain 未注册: {domain_code}")
    if rebalance_frequency not in REBALANCE_FREQUENCIES:
        raise ValueError(f"调仓频率未注册: {rebalance_frequency}")
    if candidate_side not in CANDIDATE_SIDES:
        raise ValueError(f"候选侧未注册: {candidate_side}")
    alias = factor_alias(factor_code)
    code = f"FDM_{domain_code.upper()}_{alias}_{rebalance_frequency.upper()}_{candidate_side.upper()}_V1"
    benchmark = domains.benchmark(domain_code)
    benchmark_code = benchmark.components[0] if benchmark.kind == "official_index" else f"COMPOSITE:{domain_code}"
    attrs = {
        "strategy_code": code,
        "strategy_name": (f"{domain_code}-{factor_code}-{rebalance_frequency}-{candidate_side}候选"),
        "description": (
            f"{factor_code} 在 {domain_code} 域内的{rebalance_frequency} {candidate_side} 等权 long-only 候选账户"
        ),
        "factor_code": factor_code,
        "domain_code": domain_code,
        "rebalance_frequency": rebalance_frequency,
        "candidate_side": candidate_side,
        "benchmark_kind": benchmark.kind,
        "benchmark_code": benchmark_code,
        "benchmark_name": benchmark.name,
        "benchmark_field": benchmark.close_matrix,
        "benchmark_components": benchmark.components,
        "benchmark_weight_field": benchmark.weight_matrix or "",
        "benchmark_weight_lag": benchmark.weight_lag,
        "tags": {
            "horizon": "W" if rebalance_frequency == "weekly" else "M",
            "asset": "stock",
            "turnover": "mid",
            "domain": domain_code,
            "factor_pool": FACTOR_POOL_ID,
            "candidate_side": candidate_side,
        },
        "__module__": __name__,
    }
    return type(code, (Strategy,), attrs)


def iter_cell_strategy_classes() -> tuple[type[Strategy], ...]:
    """按注册维度确定性展开候选账户。"""
    factor_codes = FACTOR_POOL_CODES
    aliases = [factor_alias(code) for code in factor_codes]
    if len(aliases) != len(set(aliases)):
        raise ValueError("factor alias 冲突；禁止随机后缀")
    classes: list[type[Strategy]] = [
        build_cell_strategy(
            factor_code,
            domain_code,
            rebalance_frequency,
            candidate_side,
        )
        for domain_code in DOMAIN_CODES
        for factor_code in factor_codes
        for rebalance_frequency in REBALANCE_FREQUENCIES
        for candidate_side in CANDIDATE_SIDES
    ]
    codes = [strategy.strategy_code for strategy in classes]
    if len(codes) != EXPECTED_CANDIDATE_ACCOUNTS or len(codes) != len(set(codes)):
        raise AssertionError(f"策略笛卡尔积异常: total={len(codes)}, unique={len(set(codes))}")
    return tuple(classes)


def _normalize_eligibility_schema(eligibility: pd.DataFrame) -> pd.DataFrame:
    """把可复用旧账户的资格诊断列确定性投影到当前 schema。"""
    required = {"coverage", "domain_size", "group_count", "reason"}
    missing = sorted(required - set(eligibility.columns))
    if missing:
        raise ValueError(f"资格表缺少 schema 投影字段: {missing}")
    out = eligibility.copy()
    old_gate = out["reason"].astype(str).eq("coverage_below_threshold")
    if old_gate.any():
        raise ValueError(f"资格表仍含旧覆盖率硬门记录: rows={int(old_gate.sum())}")

    domain_size = pd.to_numeric(out["domain_size"], errors="coerce").fillna(0.0)
    group_count = pd.to_numeric(out["group_count"], errors="coerce")
    coverage = pd.to_numeric(out["coverage"], errors="coerce")
    if "forms_signal" in out:
        forms_signal = out["forms_signal"].fillna(True).astype(bool)
    else:
        forms_signal = pd.Series(True, index=out.index, dtype=bool)
    derived_valid = np.rint((coverage * domain_size).fillna(0.0)).astype("int64")
    derived_minimum = pd.Series(0, index=out.index, dtype="int64")
    # 未在本周期内解析出有效因子截面的计划行不形成信号；此时没有
    # Top/Bottom 分离门槛，minimum_valid_score_count 按信号生成器保持 0。
    valid_group = forms_signal & domain_size.gt(0.0) & group_count.gt(0.0)
    derived_minimum.loc[valid_group] = (
        2.0 * np.ceil(domain_size.loc[valid_group] / group_count.loc[valid_group])
    ).astype("int64")

    for column, derived in (
        ("valid_score_count", derived_valid),
        ("minimum_valid_score_count", derived_minimum),
    ):
        if column in out:
            existing = pd.to_numeric(out[column], errors="coerce")
            mismatch = existing.notna() & existing.ne(derived)
            if mismatch.any():
                raise ValueError(f"资格表 {column} 与确定性投影不一致: rows={int(mismatch.sum())}")
        out[column] = derived

    impossible_active = out["active"].astype(bool) & derived_valid.lt(derived_minimum)
    if impossible_active.any():
        raise ValueError(f"active 资格行不满足 top/bottom 可分离条件: rows={int(impossible_active.sum())}")
    signal_date = pd.to_datetime(out["signal_date"]).dt.normalize()
    if "scheduled_signal_date" in out:
        scheduled = pd.to_datetime(out["scheduled_signal_date"]).dt.normalize()
    else:
        scheduled = signal_date.copy()
    if "signal_delay_trading_days" in out:
        delay = pd.to_numeric(out["signal_delay_trading_days"], errors="coerce").fillna(0).astype("int64")
        invalid_delay = delay.lt(0) | (delay.eq(0) & scheduled.ne(signal_date))
        if invalid_delay.any():
            raise ValueError(f"资格表 signal_delay_trading_days 非法: rows={int(invalid_delay.sum())}")
    else:
        delay = pd.Series(0, index=out.index, dtype="int64")
    out["scheduled_signal_date"] = scheduled
    out["signal_delay_trading_days"] = delay
    out["forms_signal"] = forms_signal
    return out


def _timing_forward_returns(
    sleeve_nav: pd.DataFrame,
    *,
    rebalance_frequency: str,
) -> pd.DataFrame:
    """把已实现因子袖套净值转换为下一调仓区间标签。"""
    required = {"date", "factor", "excess_nav", "active"}
    missing = sorted(required - set(sleeve_nav.columns))
    if missing:
        raise ValueError(f"timing sleeve_nav 缺列: {missing}")
    frame = sleeve_nav.loc[:, sorted(required)].copy()
    frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
    frame["factor"] = frame["factor"].astype(str)
    frame["excess_nav"] = pd.to_numeric(frame["excess_nav"], errors="coerce")
    frame["active"] = frame["active"].fillna(False).astype(bool)
    duplicated = frame.duplicated(["date", "factor"], keep=False)
    if duplicated.any():
        raise ValueError(f"timing sleeve_nav date×factor 重复: rows={int(duplicated.sum())}")

    calendar = pd.DatetimeIndex(frame["date"].drop_duplicates()).sort_values()
    schedule = build_rebalance_schedule(calendar, rebalance_frequency).copy()
    if schedule.empty:
        return pd.DataFrame(
            columns=[
                "signal_date",
                "entry_date",
                "exit_date",
                "factor",
                "forward_excess_return",
                "future_active",
                "period_complete",
            ]
        )
    schedule["period_complete"] = schedule["next_execution_date"].notna()
    schedule["exit_date"] = pd.to_datetime(schedule["next_execution_date"]).fillna(calendar.max())
    schedule["exit_date"] = pd.to_datetime(schedule["exit_date"]).dt.normalize()
    schedule = schedule.loc[
        pd.to_datetime(schedule["execution_date"]).dt.normalize().lt(schedule["exit_date"])
    ].copy()
    if schedule.empty:
        return pd.DataFrame(
            columns=[
                "signal_date",
                "entry_date",
                "exit_date",
                "factor",
                "forward_excess_return",
                "future_active",
                "period_complete",
            ]
        )

    rows: list[dict[str, Any]] = []
    for factor_code, factor_frame in frame.groupby("factor", sort=True):
        factor_frame = factor_frame.set_index("date").sort_index()
        nav = factor_frame["excess_nav"]
        active = factor_frame["active"]
        for period in schedule.itertuples(index=False):
            signal_date = pd.Timestamp(period.signal_date).normalize()
            entry_date = pd.Timestamp(period.execution_date).normalize()
            exit_date = pd.Timestamp(period.exit_date).normalize()
            entry_nav = nav.get(entry_date, np.nan)
            exit_nav = nav.get(exit_date, np.nan)
            interval_active = active.loc[entry_date:exit_date]
            expected_interval = calendar[(calendar >= entry_date) & (calendar <= exit_date)]
            future_active = bool(
                len(interval_active) == len(expected_interval)
                and pd.DatetimeIndex(interval_active.index).equals(expected_interval)
                and interval_active.all()
            )
            forward_return = np.nan
            if pd.notna(entry_nav) and pd.notna(exit_nav) and float(entry_nav) != 0.0:
                forward_return = float(exit_nav) / float(entry_nav) - 1.0
            rows.append(
                {
                    "signal_date": signal_date,
                    "entry_date": entry_date,
                    "exit_date": exit_date,
                    "factor": factor_code,
                    "forward_excess_return": forward_return,
                    "future_active": future_active,
                    "period_complete": bool(period.period_complete),
                }
            )
    return pd.DataFrame(rows)


def _timing_percentile_signals(
    metric_values: pd.DataFrame,
    signal_dates: pd.DatetimeIndex,
    *,
    metric_scope: str,
) -> pd.DataFrame:
    """用每个因子自身截至 T 的一年历史分位生成 0~9 档信号。"""
    required = {"date", "factor", "value"}
    missing = sorted(required - set(metric_values.columns))
    if missing:
        raise ValueError(f"timing metric_values 缺列: {missing}")
    if metric_scope not in {
        "daily_nav",
        "daily_holdings",
        "daily_cross_section",
        "period_series",
    }:
        raise ValueError(f"未知 timing metric scope: {metric_scope}")

    frame = metric_values.loc[:, ["date", "factor", "value"]].copy()
    frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
    frame["factor"] = frame["factor"].astype(str)
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.dropna(subset=["date"]).sort_values(["factor", "date"])
    duplicated = frame.duplicated(["date", "factor"], keep=False)
    if duplicated.any():
        raise ValueError(f"timing metric date×factor 重复: rows={int(duplicated.sum())}")

    normalized_signal_dates = pd.DatetimeIndex(signal_dates).normalize().sort_values().unique()
    exact_date = metric_scope != "period_series"
    if exact_date:
        features = _timing_daily_percentile_features_wide(frame, normalized_signal_dates)
        if features.empty:
            features["signal"] = pd.Series(dtype="int64")
            return features.loc[
                :,
                [
                    "signal_date",
                    "metric_date",
                    "factor",
                    "metric_value",
                    "percentile",
                    "signal",
                    "history_observations",
                ],
            ]
        signal = np.ceil(
            features["percentile"].to_numpy(dtype=float) * len(TIMING_SIGNAL_LABELS)
        ).astype("int64") - 1
        features["signal"] = np.clip(
            signal,
            TIMING_SIGNAL_LABELS[0],
            TIMING_SIGNAL_LABELS[-1],
        )
        return features.loc[
            :,
            [
                "signal_date",
                "metric_date",
                "factor",
                "metric_value",
                "percentile",
                "signal",
                "history_observations",
            ],
        ]

    rows: list[dict[str, Any]] = []
    for factor_code, factor_frame in frame.groupby("factor", sort=True):
        valid = factor_frame.dropna(subset=["value"]).set_index("date")["value"].sort_index()
        if valid.empty:
            continue
        first_valid_date = pd.Timestamp(valid.index[0]).normalize()
        for signal_date_raw in normalized_signal_dates:
            signal_date = pd.Timestamp(signal_date_raw).normalize()
            cutoff = signal_date - pd.DateOffset(years=TIMING_LOOKBACK_YEARS)
            if first_valid_date > cutoff:
                continue
            history = valid.loc[(valid.index >= cutoff) & (valid.index <= signal_date)]
            if len(history) < TIMING_MIN_HISTORY_OBSERVATIONS:
                continue
            if exact_date:
                if signal_date not in history.index:
                    continue
                metric_date = signal_date
            else:
                metric_date = pd.Timestamp(history.index[-1]).normalize()
            current_value = float(history.loc[metric_date])
            percentile = float(history.rank(method="average", pct=True).loc[metric_date])
            signal = min(
                TIMING_SIGNAL_LABELS[-1],
                max(
                    TIMING_SIGNAL_LABELS[0],
                    int(math.ceil(percentile * len(TIMING_SIGNAL_LABELS)) - 1),
                ),
            )
            rows.append(
                {
                    "signal_date": signal_date,
                    "metric_date": metric_date,
                    "factor": factor_code,
                    "metric_value": current_value,
                    "percentile": percentile,
                    "signal": signal,
                    "history_observations": int(len(history)),
                }
            )
    return pd.DataFrame(
        rows,
        columns=[
            "signal_date",
            "metric_date",
            "factor",
            "metric_value",
            "percentile",
            "signal",
            "history_observations",
        ],
    )


def _timing_daily_percentile_features_wide(
    frame: pd.DataFrame,
    signal_dates: pd.DatetimeIndex,
) -> pd.DataFrame:
    """宽表向量计算各因子自身一日历年历史分位。"""
    columns = [
        "signal_date",
        "metric_date",
        "factor",
        "metric_value",
        "percentile",
        "history_observations",
    ]
    normalized_signal_dates = pd.DatetimeIndex(signal_dates).normalize().sort_values().unique()
    if frame.empty or normalized_signal_dates.empty:
        return pd.DataFrame(columns=columns)
    wide = frame.pivot(index="date", columns="factor", values="value").sort_index()
    selected_dates = normalized_signal_dates.intersection(wide.index)
    if selected_dates.empty:
        return pd.DataFrame(columns=columns)
    wide_values = wide.to_numpy(dtype=float)
    percentile_values_all = np.full(wide_values.shape, np.nan, dtype=float)
    observation_values_all = np.zeros(wide_values.shape, dtype="int16")
    left_positions = np.asarray(
        [
            wide.index.searchsorted(
                date - pd.DateOffset(years=TIMING_LOOKBACK_YEARS),
                side="left",
            )
            for date in wide.index
        ],
        dtype="int64",
    )
    for row_position, left_position in enumerate(left_positions):
        window_values = wide_values[left_position : row_position + 1]
        current_values = wide_values[row_position]
        valid_window = np.isfinite(window_values)
        observation_count = valid_window.sum(axis=0)
        less_count = (window_values < current_values).sum(axis=0)
        equal_count = (window_values == current_values).sum(axis=0)
        valid_current = np.isfinite(current_values) & (observation_count > 0)
        observation_values_all[row_position] = observation_count.astype("int16")
        percentile_values_all[row_position, valid_current] = (
            less_count[valid_current] + (equal_count[valid_current] + 1.0) / 2.0
        ) / observation_count[valid_current]
    selected_positions = wide.index.get_indexer(selected_dates)
    current_values = wide_values[selected_positions]
    percentile_values = percentile_values_all[selected_positions]
    observation_values = observation_values_all[selected_positions].astype(float)

    first_valid = np.full(len(wide.columns), np.datetime64("NaT"), dtype="datetime64[ns]")
    for column_position, column in enumerate(wide.columns):
        valid_dates = wide.index[wide[column].notna()]
        if len(valid_dates):
            first_valid[column_position] = valid_dates[0].to_datetime64()
    cutoffs = pd.DatetimeIndex(
        [date - pd.DateOffset(years=TIMING_LOOKBACK_YEARS) for date in selected_dates]
    ).to_numpy(dtype="datetime64[ns]")
    complete_span = (~np.isnat(first_valid))[None, :] & (
        first_valid[None, :] <= cutoffs[:, None]
    )
    valid = (
        np.isfinite(current_values)
        & np.isfinite(percentile_values)
        & (observation_values >= TIMING_MIN_HISTORY_OBSERVATIONS)
        & complete_span
    )
    date_positions, factor_positions = np.nonzero(valid)
    if len(date_positions) == 0:
        return pd.DataFrame(columns=columns)
    result = pd.DataFrame(
        {
            "signal_date": selected_dates.to_numpy(dtype="datetime64[ns]")[date_positions],
            "metric_date": selected_dates.to_numpy(dtype="datetime64[ns]")[date_positions],
            "factor": wide.columns.to_numpy(dtype=object)[factor_positions],
            "metric_value": current_values[date_positions, factor_positions],
            "percentile": percentile_values[date_positions, factor_positions],
            "history_observations": observation_values[
                date_positions, factor_positions
            ].astype("int64"),
        }
    )
    return result.sort_values(["factor", "signal_date"]).reset_index(drop=True).loc[:, columns]


def _timing_daily_forward_returns(
    sleeve_nav: pd.DataFrame,
    *,
    forward_days: int,
) -> pd.DataFrame:
    """生成 T+1 close 起、向后固定交易日数的日频 sleeve 超额收益。"""
    if forward_days <= 0:
        raise ValueError(f"indicator IC forward_days 必须为正整数: {forward_days}")
    required = {"date", "factor", "excess_nav", "active"}
    missing = sorted(required - set(sleeve_nav.columns))
    if missing:
        raise ValueError(f"indicator IC sleeve_nav 缺列: {missing}")
    frame = sleeve_nav.loc[:, ["date", "factor", "excess_nav", "active"]].copy()
    frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
    frame["factor"] = frame["factor"].astype(str)
    frame["excess_nav"] = pd.to_numeric(frame["excess_nav"], errors="coerce")
    frame["active"] = frame["active"].fillna(False).astype(bool)
    frame = frame.dropna(subset=["date"]).sort_values(["factor", "date"])
    duplicated = frame.duplicated(["date", "factor"], keep=False)
    if duplicated.any():
        raise ValueError(f"indicator IC sleeve_nav date×factor 重复: rows={int(duplicated.sum())}")

    calendar = pd.DatetimeIndex(frame["date"].drop_duplicates()).sort_values()
    outputs: list[pd.DataFrame] = []
    for factor_code, factor_frame in frame.groupby("factor", sort=True):
        factor_frame = factor_frame.sort_values("date").reset_index(drop=True)
        factor_dates = pd.DatetimeIndex(factor_frame["date"])
        expected_dates = calendar[(calendar >= factor_dates.min()) & (calendar <= factor_dates.max())]
        if not factor_dates.equals(expected_dates):
            raise ValueError(f"indicator IC sleeve 日历不连续: factor={factor_code}")
        count = len(factor_frame)
        signal_count = count - forward_days - 1
        if signal_count <= 0:
            continue
        signal_positions = np.arange(signal_count, dtype="int64")
        entry_positions = signal_positions + 1
        exit_positions = entry_positions + forward_days
        nav = factor_frame["excess_nav"].to_numpy(dtype=float)
        active = factor_frame["active"].to_numpy(dtype=bool)
        invalid = (~active) | (~np.isfinite(nav))
        invalid_prefix = np.concatenate(([0], np.cumsum(invalid.astype("int64"))))
        future_active = invalid_prefix[exit_positions + 1] - invalid_prefix[entry_positions] == 0
        entry_nav = nav[entry_positions]
        exit_nav = nav[exit_positions]
        valid = future_active & np.isfinite(entry_nav) & np.isfinite(exit_nav) & (np.abs(entry_nav) > 1e-15)
        if not valid.any():
            continue
        outputs.append(
            pd.DataFrame(
                {
                    "signal_date": factor_dates[signal_positions[valid]],
                    "entry_date": factor_dates[entry_positions[valid]],
                    "exit_date": factor_dates[exit_positions[valid]],
                    "factor": factor_code,
                    "forward_days": int(forward_days),
                    "forward_excess_return": exit_nav[valid] / entry_nav[valid] - 1.0,
                }
            )
        )
    if not outputs:
        return pd.DataFrame(
            columns=[
                "signal_date",
                "entry_date",
                "exit_date",
                "factor",
                "forward_days",
                "forward_excess_return",
            ]
        )
    return pd.concat(outputs, ignore_index=True)


def _timing_historical_percentile_features(
    metric_values: pd.DataFrame,
    signal_dates: pd.DatetimeIndex,
    *,
    metric_scope: str,
) -> pd.DataFrame:
    """计算每个因子在每个日频 IC 信号日的一年历史分位。"""
    required = {"date", "factor", "value"}
    missing = sorted(required - set(metric_values.columns))
    if missing:
        raise ValueError(f"indicator IC metric_values 缺列: {missing}")
    if metric_scope not in {
        "daily_nav",
        "daily_holdings",
        "daily_cross_section",
        "period_series",
    }:
        raise ValueError(f"未知 indicator IC metric scope: {metric_scope}")

    normalized_signal_dates = pd.DatetimeIndex(signal_dates).normalize().sort_values().unique()
    columns = [
        "signal_date",
        "metric_date",
        "factor",
        "metric_value",
        "percentile",
        "history_observations",
    ]
    if normalized_signal_dates.empty:
        return pd.DataFrame(columns=columns)

    frame = metric_values.loc[:, ["date", "factor", "value"]].copy()
    frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
    frame["factor"] = frame["factor"].astype(str)
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.dropna(subset=["date"]).sort_values(["factor", "date"])
    duplicated = frame.duplicated(["date", "factor"], keep=False)
    if duplicated.any():
        raise ValueError(f"indicator IC metric date×factor 重复: rows={int(duplicated.sum())}")

    if metric_scope == "period_series":
        sparse = _timing_percentile_signals(
            frame,
            normalized_signal_dates,
            metric_scope=metric_scope,
        )
        return sparse.loc[:, columns]

    return _timing_daily_percentile_features_wide(frame, normalized_signal_dates).loc[
        :, columns
    ]


def build_timing_indicator_ic(
    metric_values: pd.DataFrame,
    daily_forward: pd.DataFrame,
    *,
    domain_code: str,
    rebalance_frequency: str,
    metric_code: str,
    horizon: int | None,
    metric_scope: str,
) -> pd.DataFrame:
    """计算一个研究组合的日频因子截面指标 IC。"""
    required_metric = {"date", "factor", "value"}
    missing_metric = sorted(required_metric - set(metric_values.columns))
    if missing_metric:
        raise ValueError(f"indicator IC metric_values 缺列: {missing_metric}")
    required_forward = {
        "signal_date",
        "entry_date",
        "exit_date",
        "factor",
        "forward_days",
        "forward_excess_return",
    }
    missing_forward = sorted(required_forward - set(daily_forward.columns))
    if missing_forward:
        raise ValueError(f"indicator IC daily_forward 缺列: {missing_forward}")
    if metric_scope not in {
        "daily_nav",
        "daily_holdings",
        "daily_cross_section",
        "period_series",
    }:
        raise ValueError(f"未知 indicator IC metric scope: {metric_scope}")

    forward = daily_forward.loc[:, sorted(required_forward)].copy()
    for column in ("signal_date", "entry_date", "exit_date"):
        forward[column] = pd.to_datetime(forward[column]).dt.normalize()
    forward["factor"] = forward["factor"].astype(str)
    forward["forward_excess_return"] = pd.to_numeric(
        forward["forward_excess_return"], errors="coerce"
    )
    features = _timing_historical_percentile_features(
        metric_values,
        pd.DatetimeIndex(forward["signal_date"].drop_duplicates()),
        metric_scope=metric_scope,
    )
    merged = forward.merge(
        features,
        on=["signal_date", "factor"],
        how="inner",
        validate="one_to_one",
    )
    columns = [
        "study_id",
        "domain",
        "rebalance_frequency",
        "metric",
        "horizon",
        "metric_scope",
        "signal_date",
        "entry_date",
        "exit_date",
        "forward_days",
        "factor_count",
        "indicator_ic",
        "cumulative_indicator_ic",
        "cumulative_ic_win_rate",
    ]
    if merged.empty:
        return pd.DataFrame(columns=columns)
    merged = merged.loc[
        np.isfinite(pd.to_numeric(merged["percentile"], errors="coerce"))
        & np.isfinite(pd.to_numeric(merged["forward_excess_return"], errors="coerce"))
    ].copy()
    duplicated = merged.duplicated(["signal_date", "factor"], keep=False)
    if duplicated.any():
        raise ValueError(f"indicator IC signal_date×factor 重复: rows={int(duplicated.sum())}")
    merged["metric_rank"] = merged.groupby("signal_date", sort=False)["percentile"].rank(
        method="average"
    )
    merged["return_rank"] = merged.groupby("signal_date", sort=False)[
        "forward_excess_return"
    ].rank(method="average")
    merged["rank_product"] = merged["metric_rank"] * merged["return_rank"]
    merged["metric_rank_sq"] = merged["metric_rank"] ** 2
    merged["return_rank_sq"] = merged["return_rank"] ** 2
    grouped = (
        merged.groupby(
            ["signal_date", "entry_date", "exit_date", "forward_days"],
            as_index=False,
            sort=True,
        )
        .agg(
            factor_count=("factor", "nunique"),
            row_count=("factor", "size"),
            metric_rank_sum=("metric_rank", "sum"),
            return_rank_sum=("return_rank", "sum"),
            rank_product_sum=("rank_product", "sum"),
            metric_rank_sq_sum=("metric_rank_sq", "sum"),
            return_rank_sq_sum=("return_rank_sq", "sum"),
        )
    )
    if not grouped["factor_count"].eq(grouped["row_count"]).all():
        raise ValueError("indicator IC 截面含重复因子")
    observations = grouped["factor_count"].to_numpy(dtype=float)
    covariance = (
        grouped["rank_product_sum"].to_numpy(dtype=float)
        - grouped["metric_rank_sum"].to_numpy(dtype=float)
        * grouped["return_rank_sum"].to_numpy(dtype=float)
        / observations
    )
    metric_variance = (
        grouped["metric_rank_sq_sum"].to_numpy(dtype=float)
        - grouped["metric_rank_sum"].to_numpy(dtype=float) ** 2 / observations
    )
    return_variance = (
        grouped["return_rank_sq_sum"].to_numpy(dtype=float)
        - grouped["return_rank_sum"].to_numpy(dtype=float) ** 2 / observations
    )
    denominator = np.sqrt(np.maximum(metric_variance, 0.0) * np.maximum(return_variance, 0.0))
    valid_ic = (observations >= 3) & np.isfinite(denominator) & (denominator > 1e-15)
    grouped = grouped.loc[valid_ic].copy()
    grouped["indicator_ic"] = np.clip(covariance[valid_ic] / denominator[valid_ic], -1.0, 1.0)
    grouped = grouped.sort_values("signal_date").reset_index(drop=True)
    grouped["cumulative_indicator_ic"] = grouped["indicator_ic"].cumsum()
    grouped["cumulative_ic_win_rate"] = grouped["indicator_ic"].gt(0.0).expanding().mean()
    study_id = "|".join(
        [domain_code, rebalance_frequency, metric_code, "raw" if horizon is None else str(int(horizon))]
    )
    grouped["study_id"] = study_id
    grouped["domain"] = domain_code
    grouped["rebalance_frequency"] = rebalance_frequency
    grouped["metric"] = metric_code
    grouped["horizon"] = pd.Series([horizon] * len(grouped), dtype="Int64")
    grouped["metric_scope"] = metric_scope
    return grouped.loc[:, columns]


def _rank_spearman(values: Sequence[float]) -> float:
    """计算固定十档序号与十条净值之间的 Spearman 相关。"""
    array = np.asarray(values, dtype=float)
    if len(array) != len(TIMING_SIGNAL_LABELS) or not np.isfinite(array).all():
        return np.nan
    ranks = pd.Series(array).rank(method="average").to_numpy(dtype=float)
    if float(np.std(ranks, ddof=1)) <= 0.0:
        return np.nan
    return float(np.corrcoef(np.asarray(TIMING_SIGNAL_LABELS, dtype=float), ranks)[0, 1])


def build_metric_timing_study(
    metric_values: pd.DataFrame,
    sleeve_nav: pd.DataFrame,
    *,
    domain_code: str,
    rebalance_frequency: str,
    metric_code: str,
    horizon: int | None,
    metric_scope: str,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """构建一个 domain×frequency×metric×horizon 的十档择时研究。"""
    if domain_code not in TIMING_STUDY_DOMAIN_CODES:
        raise ValueError(f"timing 研究域未注册: {domain_code}")
    if rebalance_frequency not in REBALANCE_FREQUENCIES:
        raise ValueError(f"timing 研究频率未注册: {rebalance_frequency}")
    study_id = "|".join(
        [domain_code, rebalance_frequency, metric_code, "raw" if horizon is None else str(int(horizon))]
    )
    forward = _timing_forward_returns(
        sleeve_nav,
        rebalance_frequency=rebalance_frequency,
    )
    signal_dates = pd.DatetimeIndex(forward["signal_date"].drop_duplicates())
    signals = _timing_percentile_signals(
        metric_values,
        signal_dates,
        metric_scope=metric_scope,
    )
    signals = signals.merge(
        forward,
        on=["signal_date", "factor"],
        how="left",
        validate="one_to_one",
    )
    signals["valid_forward"] = (
        signals["future_active"].fillna(False).astype(bool)
        & pd.to_numeric(signals["forward_excess_return"], errors="coerce").notna()
    )
    valid_signals = signals.loc[signals["valid_forward"]]
    present = valid_signals.groupby("signal_date")["signal"].agg(
        lambda values: frozenset(int(v) for v in values)
    )
    complete_dates = set(
        signals.loc[signals["period_complete"].fillna(False).astype(bool), "signal_date"]
    )
    comparable_dates = set(
        present.index[present.eq(frozenset(TIMING_SIGNAL_LABELS))]
    ).intersection(complete_dates)
    signals["comparable_period"] = signals["signal_date"].isin(comparable_dates)
    signals["study_id"] = study_id
    signals["domain"] = domain_code
    signals["rebalance_frequency"] = rebalance_frequency
    signals["metric"] = metric_code
    signals["horizon"] = pd.Series([horizon] * len(signals), dtype="Int64")
    signals["metric_scope"] = metric_scope

    period_columns = ["signal_date", "entry_date", "exit_date", "period_complete"]
    periods = forward.loc[:, period_columns].drop_duplicates().sort_values("signal_date")
    if periods.duplicated("signal_date", keep=False).any():
        raise ValueError("timing 调仓周期 signal_date 对应多个执行区间")
    if signals.empty:
        periods = periods.iloc[0:0]
    else:
        first_signal_date = pd.Timestamp(signals["signal_date"].min()).normalize()
        periods = periods.loc[periods["signal_date"].ge(first_signal_date)]

    bucket_returns = (
        signals.loc[signals["valid_forward"]]
        .groupby([*period_columns, "signal"], as_index=False)
        .agg(
            bucket_return=("forward_excess_return", "mean"),
            factor_count=("factor", "nunique"),
        )
    )
    if periods.empty:
        bucket_nav = pd.DataFrame(
            columns=[
                *period_columns,
                "signal",
                "bucket_return",
                "factor_count",
                "bucket_active",
                "comparable_period",
                "bucket_nav",
            ]
        )
    else:
        signal_grid = pd.DataFrame({"signal": TIMING_SIGNAL_LABELS, "_join_key": 1})
        bucket_nav = (
            periods.assign(_join_key=1)
            .merge(signal_grid, on="_join_key", how="inner", validate="many_to_many")
            .drop(columns="_join_key")
            .merge(
                bucket_returns,
                on=[*period_columns, "signal"],
                how="left",
                validate="one_to_one",
            )
        )
        bucket_nav["factor_count"] = (
            pd.to_numeric(bucket_nav["factor_count"], errors="coerce").fillna(0).astype("int64")
        )
        bucket_nav["bucket_active"] = bucket_nav["factor_count"].gt(0)
        bucket_nav["bucket_return"] = pd.to_numeric(
            bucket_nav["bucket_return"], errors="coerce"
        ).fillna(0.0)
        bucket_nav["comparable_period"] = (
            bucket_nav["period_complete"].astype(bool)
            & bucket_nav.groupby("signal_date")["bucket_active"].transform("all")
        )
        bucket_nav = bucket_nav.sort_values(["signal", "signal_date"])
        bucket_nav["bucket_nav"] = bucket_nav.groupby("signal", sort=False)[
            "bucket_return"
        ].transform(lambda values: (1.0 + values).cumprod())
        bucket_nav = bucket_nav.sort_values(["exit_date", "signal"]).reset_index(drop=True)
    bucket_nav["study_id"] = study_id
    bucket_nav["domain"] = domain_code
    bucket_nav["rebalance_frequency"] = rebalance_frequency
    bucket_nav["metric"] = metric_code
    bucket_nav["horizon"] = pd.Series([horizon] * len(bucket_nav), dtype="Int64")

    monotonicity_rows: list[dict[str, Any]] = []
    comparable_bucket_nav = bucket_nav.loc[bucket_nav["comparable_period"].fillna(False)]
    for exit_date, date_frame in comparable_bucket_nav.groupby("exit_date", sort=True):
        values = date_frame.set_index("signal")["bucket_nav"].reindex(TIMING_SIGNAL_LABELS)
        if values.isna().any():
            continue
        navs = values.to_numpy(dtype=float)
        monotonicity_rows.append(
            {
                "study_id": study_id,
                "domain": domain_code,
                "rebalance_frequency": rebalance_frequency,
                "metric": metric_code,
                "horizon": horizon,
                "exit_date": pd.Timestamp(exit_date).normalize(),
                "monotonicity_spearman": _rank_spearman(navs),
                "exact_increasing": bool(
                    np.all(np.diff(navs) >= -1e-12) and navs[-1] > navs[0] + 1e-12
                ),
                "exact_decreasing": bool(
                    np.all(np.diff(navs) <= 1e-12) and navs[0] > navs[-1] + 1e-12
                ),
                **{
                    f"bucket_{signal}_nav": float(navs[position])
                    for position, signal in enumerate(TIMING_SIGNAL_LABELS)
                },
            }
        )
    monotonicity = pd.DataFrame(monotonicity_rows)
    if monotonicity.empty:
        monotonicity = pd.DataFrame(
            columns=[
                "study_id",
                "domain",
                "rebalance_frequency",
                "metric",
                "horizon",
                "exit_date",
                "monotonicity_spearman",
                "exact_increasing",
                "exact_decreasing",
                *[f"bucket_{signal}_nav" for signal in TIMING_SIGNAL_LABELS],
            ]
        )
    monotonicity["horizon"] = pd.Series([horizon] * len(monotonicity), dtype="Int64")

    terminal = {signal: np.nan for signal in TIMING_SIGNAL_LABELS}
    if not bucket_nav.empty:
        terminal.update(
            {
                int(signal): float(value)
                for signal, value in bucket_nav.groupby("signal")["bucket_nav"].last().items()
            }
        )
    comparable_periods = int(monotonicity["exit_date"].nunique()) if not monotonicity.empty else 0
    exact_increasing_rate = (
        float(monotonicity["exact_increasing"].mean()) if comparable_periods else np.nan
    )
    exact_decreasing_rate = (
        float(monotonicity["exact_decreasing"].mean()) if comparable_periods else np.nan
    )
    comparable_terminal_values = np.full(len(TIMING_SIGNAL_LABELS), np.nan, dtype=float)
    if comparable_periods:
        latest_comparable = monotonicity.sort_values("exit_date").iloc[-1]
        comparable_terminal_values = np.asarray(
            [latest_comparable[f"bucket_{signal}_nav"] for signal in TIMING_SIGNAL_LABELS],
            dtype=float,
        )
    terminal_rho = _rank_spearman(comparable_terminal_values)
    classification = "insufficient_history"
    if (
        comparable_periods >= TIMING_MIN_CLASSIFICATION_PERIODS
        and np.isfinite(comparable_terminal_values).all()
    ):
        if (
            np.all(np.diff(comparable_terminal_values) >= -1e-12)
            and comparable_terminal_values[-1] > comparable_terminal_values[0] + 1e-12
            and exact_increasing_rate > 0.5
        ):
            classification = "stable_momentum"
        elif (
            np.all(np.diff(comparable_terminal_values) <= 1e-12)
            and comparable_terminal_values[0] > comparable_terminal_values[-1] + 1e-12
            and exact_decreasing_rate > 0.5
        ):
            classification = "stable_reversal"
        else:
            classification = "unstable"
    summary = {
        "study_id": study_id,
        "domain": domain_code,
        "rebalance_frequency": rebalance_frequency,
        "metric": metric_code,
        "horizon": horizon,
        "metric_scope": metric_scope,
        "signal_rows": int(len(signals)),
        "valid_forward_rows": int(signals["valid_forward"].sum()),
        "comparable_periods": comparable_periods,
        "periods": int(bucket_nav["signal_date"].nunique()) if not bucket_nav.empty else 0,
        "cash_bucket_periods": (
            int(bucket_nav["factor_count"].eq(0).sum()) if not bucket_nav.empty else 0
        ),
        "latest_period_complete": (
            bool(bucket_nav.sort_values("exit_date")["period_complete"].iloc[-1])
            if not bucket_nav.empty
            else False
        ),
        "first_exit_date": (
            pd.Timestamp(bucket_nav["exit_date"].min()).normalize()
            if not bucket_nav.empty
            else pd.NaT
        ),
        "last_exit_date": (
            pd.Timestamp(bucket_nav["exit_date"].max()).normalize()
            if not bucket_nav.empty
            else pd.NaT
        ),
        **{
            f"bucket_{signal}_final_nav": terminal[signal]
            for signal in TIMING_SIGNAL_LABELS
        },
        "extreme_nav_spread": terminal[TIMING_SIGNAL_LABELS[-1]] - terminal[TIMING_SIGNAL_LABELS[0]],
        "terminal_monotonicity_spearman": terminal_rho,
        "mean_historical_monotonicity_spearman": (
            float(monotonicity["monotonicity_spearman"].mean())
            if comparable_periods
            else np.nan
        ),
        "positive_historical_spearman_rate": (
            float(monotonicity["monotonicity_spearman"].gt(0.0).mean())
            if comparable_periods
            else np.nan
        ),
        "exact_increasing_rate": exact_increasing_rate,
        "exact_decreasing_rate": exact_decreasing_rate,
        "classification": classification,
    }
    return signals, bucket_nav, monotonicity, summary


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class _ParquetStream:
    """以稳定 schema 原子写入一组同结构 DataFrame。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.tmp_path = path.with_suffix(path.suffix + ".tmp")
        self.tmp_path.unlink(missing_ok=True)
        self.writer: Any | None = None
        self.rows = 0

    def append(self, frame: pd.DataFrame) -> None:
        if frame.empty:
            return
        import pyarrow as pa
        import pyarrow.parquet as pq

        if self.writer is None:
            table = pa.Table.from_pandas(frame, preserve_index=False)
            self.writer = pq.ParquetWriter(self.tmp_path, table.schema)
        else:
            table = pa.Table.from_pandas(
                frame,
                schema=self.writer.schema,
                preserve_index=False,
                safe=False,
            )
        self.writer.write_table(table)
        self.rows += len(frame)

    def close(self) -> None:
        if self.writer is not None:
            self.writer.close()
        if not self.tmp_path.exists():
            raise RuntimeError(f"timing 研究产物无有效行: {self.path.name}")
        self.tmp_path.replace(self.path)


def _write_momentum_timing_report(summary: pd.DataFrame, path: Path) -> None:
    """从确定性汇总表渲染人可读研究报告。"""
    classification_labels = {
        "stable_momentum": "稳定动量",
        "stable_reversal": "稳定反转",
        "unstable": "不稳定",
        "insufficient_history": "历史不足",
    }
    counts = summary["classification"].value_counts().to_dict()
    lines = [
        "# 因子多域指标动量研究",
        "",
        "> 研究输入为本专项 latest round 已验收的 309 因子袖套超额净值与指标；本报告由确定性计算器生成。",
        "",
        "## 总览",
        "",
        f"- 研究组合: {len(summary)}",
        f"- 稳定动量: {int(counts.get('stable_momentum', 0))}",
        f"- 稳定反转: {int(counts.get('stable_reversal', 0))}",
        f"- 不稳定: {int(counts.get('unstable', 0))}",
        f"- 历史不足: {int(counts.get('insufficient_history', 0))}",
        "",
        "## 域与频率",
        "",
        "| 域 | 频率 | 稳定动量 | 稳定反转 | 不稳定 | 历史不足 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    grouped = summary.groupby(["domain", "rebalance_frequency"])["classification"]
    for (domain_code, frequency), values in grouped:
        local = values.value_counts().to_dict()
        lines.append(
            "| "
            + " | ".join(
                [
                    str(domain_code),
                    str(frequency),
                    str(int(local.get("stable_momentum", 0))),
                    str(int(local.get("stable_reversal", 0))),
                    str(int(local.get("unstable", 0))),
                    str(int(local.get("insufficient_history", 0))),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## 判定明细",
            "",
            "| 域 | 频率 | 指标 | 周期 | 判定 | 可比期数 | 0档终值 | 9档终值 | 严格递增占比 | 终值秩相关 |",
            "|---|---|---|---:|---|---:|---:|---:|---:|---:|",
        ]
    )
    ordered = summary.sort_values(
        ["classification", "exact_increasing_rate", "terminal_monotonicity_spearman"],
        ascending=[True, False, False],
        na_position="last",
    )
    for row in ordered.itertuples(index=False):
        horizon_label = "原始周期" if pd.isna(row.horizon) else str(int(row.horizon))
        lines.append(
            f"| {row.domain} | {row.rebalance_frequency} | {row.metric} | {horizon_label} | "
            f"{classification_labels.get(row.classification, row.classification)} | "
            f"{int(row.comparable_periods)} | {row.bucket_0_final_nav:.4f} | "
            f"{row.bucket_9_final_nav:.4f} | {row.exact_increasing_rate:.2%} | "
            f"{row.terminal_monotonicity_spearman:.4f} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _iter_timing_study_inputs(
    source_paths: Mapping[str, Path],
    *,
    daily_metric_codes: Sequence[str],
    holding_metric_codes: Sequence[str],
    horizons: Sequence[int],
    domain_codes: Sequence[str] = TIMING_STUDY_DOMAIN_CODES,
    frequencies: Sequence[str] = REBALANCE_FREQUENCIES,
):
    """按域和频率流式提供四档/十档研究与日频指标 IC 的共同输入。"""
    for domain_code in domain_codes:
        peer = pd.read_parquet(
            source_paths["score_spearman"],
            filters=[("domain", "==", domain_code)],
        )
        for frequency in frequencies:
            sleeve = pd.read_parquet(
                source_paths["sleeve_nav"],
                filters=[
                    ("domain", "==", domain_code),
                    ("rebalance_frequency", "==", frequency),
                ],
            )
            ic = pd.read_parquet(
                source_paths["ic_series"],
                filters=[
                    ("domain", "==", domain_code),
                    ("rebalance_frequency", "==", frequency),
                ],
            )
            ic_values = ic.rename(columns={"next_execution_date": "date", "raw_ic": "value"})
            def iter_study_specs(
                *,
                study_domain: str = domain_code,
                study_frequency: str = frequency,
                peer_frame: pd.DataFrame = peer,
                realized_ic: pd.DataFrame = ic_values,
            ):
                metric_cube = pd.read_parquet(
                    source_paths["metric_cube"],
                    filters=[
                        ("domain", "==", study_domain),
                        ("rebalance_frequency", "==", study_frequency),
                    ],
                )
                for metric_code in daily_metric_codes:
                    for horizon in horizons:
                        values = metric_cube.loc[
                            metric_cube["metric"].eq(metric_code)
                            & metric_cube["horizon"].eq(horizon),
                            ["date", "factor", "value"],
                        ]
                        yield metric_code, horizon, "daily_nav", values
                del metric_cube

                holding_cube = pd.read_parquet(
                    source_paths["holding_metric_cube"],
                    filters=[
                        ("domain", "==", study_domain),
                        ("rebalance_frequency", "==", study_frequency),
                    ],
                )
                for metric_code in holding_metric_codes:
                    for horizon in horizons:
                        values = holding_cube.loc[
                            holding_cube["metric"].eq(metric_code)
                            & holding_cube["horizon"].eq(horizon),
                            ["date", "factor", "value"],
                        ]
                        yield metric_code, horizon, "daily_holdings", values
                del holding_cube

                for horizon in horizons:
                    values = peer_frame.loc[
                        peer_frame["horizon"].eq(horizon),
                        ["date", "factor", "value"],
                    ]
                    yield "peer_score_spearman_mean", horizon, "daily_cross_section", values
                yield (
                    "domain_ic",
                    None,
                    "period_series",
                    realized_ic.loc[:, ["date", "factor", "value"]],
                )

            daily_forward = _timing_daily_forward_returns(
                sleeve,
                forward_days=TIMING_INDICATOR_IC_FORWARD_DAYS[frequency],
            )
            yield domain_code, frequency, sleeve, daily_forward, iter_study_specs()


def _timing_indicator_ic_manifest() -> dict[str, Any]:
    return {
        "frequency": "daily_trading_day",
        "feature": "own_one_calendar_year_historical_percentile",
        "lookback": "1_calendar_year_including_signal_date",
        "minimum_history_observations": TIMING_MIN_HISTORY_OBSERVATIONS,
        "percentile_method": "average_rank_pct",
        "post_percentile_standardization": "none_spearman_rank_invariant",
        "method": "cross_sectional_spearman_average_rank",
        "minimum_factors": 3,
        "entry_lag": "next_trading_day_close",
        "forward_days": dict(TIMING_INDICATOR_IC_FORWARD_DAYS),
        "future_active_policy": "complete_window_all_days_active",
        "period_series_policy": "latest_realized_value_asof_signal_date",
        "cumulative": "arithmetic_cumsum_raw_ic",
        "cumulative_win_rate": "expanding_share_raw_ic_strictly_greater_than_zero",
        "aggregation": "equal_weight_child_ic_on_same_signal_date_no_fill",
    }


def build_momentum_timing_artifacts(round_dir: str | Path) -> dict[str, Any]:
    """复用完整 round 产物，构建 3域×2频率×76 指标口径的择时研究。"""
    round_path = Path(round_dir)
    results_dir = round_path / "results"
    source_paths = {
        "metric_cube": results_dir / "metric_cube.parquet",
        "holding_metric_cube": results_dir / "holding_market_metric_cube.parquet",
        "sleeve_nav": results_dir / "sleeve_nav.parquet",
        "ic_series": results_dir / "ic_series.parquet",
        "score_spearman": results_dir / "score_spearman.parquet",
    }
    missing = [str(path) for path in source_paths.values() if not path.exists()]
    if missing:
        raise FileNotFoundError(f"timing 研究缺少源产物: {missing}")

    output_dir = results_dir / "momentum_timing"
    output_dir.mkdir(parents=True, exist_ok=True)
    streams = {
        "signals": _ParquetStream(output_dir / "signals.parquet"),
        "bucket_nav": _ParquetStream(output_dir / "bucket_nav.parquet"),
        "monotonicity": _ParquetStream(output_dir / "monotonicity.parquet"),
        "indicator_ic": _ParquetStream(output_dir / "indicator_ic.parquet"),
    }
    summaries: list[dict[str, Any]] = []
    daily_metric_codes = tuple(
        code for code in metrics.keys() if metrics.get(code).scope == "daily_nav"
    )
    holding_metric_codes = tuple(
        code for code in metrics.keys() if metrics.get(code).scope == "daily_holdings"
    )
    horizons = tuple(
        int(value) for value in parameter_sets.resolve(PARAMETER_SET_ID)["metric_horizons"]
    )
    expected_studies = len(TIMING_STUDY_DOMAIN_CODES) * len(REBALANCE_FREQUENCIES) * (
        (len(daily_metric_codes) + len(holding_metric_codes)) * len(horizons)
        + len(horizons)
        + 1
    )

    completed = False
    processed_studies = 0
    try:
        for domain_code, frequency, sleeve, daily_forward, study_specs in _iter_timing_study_inputs(
            source_paths,
            daily_metric_codes=daily_metric_codes,
            holding_metric_codes=holding_metric_codes,
            horizons=horizons,
        ):
            for metric_code, horizon, metric_scope, values in study_specs:
                signals, bucket_nav, monotonicity, summary = build_metric_timing_study(
                    values,
                    sleeve,
                    domain_code=domain_code,
                    rebalance_frequency=frequency,
                    metric_code=metric_code,
                    horizon=horizon,
                    metric_scope=metric_scope,
                )
                indicator_ic = build_timing_indicator_ic(
                    values,
                    daily_forward,
                    domain_code=domain_code,
                    rebalance_frequency=frequency,
                    metric_code=metric_code,
                    horizon=horizon,
                    metric_scope=metric_scope,
                )
                streams["signals"].append(signals)
                streams["bucket_nav"].append(bucket_nav)
                streams["monotonicity"].append(monotonicity)
                streams["indicator_ic"].append(indicator_ic)
                summaries.append(summary)
                processed_studies += 1
                if processed_studies % 10 == 0 or processed_studies == expected_studies:
                    LOGGER.info(
                        "指标动量研究进度 studies=%s/%s domain=%s frequency=%s metric=%s horizon=%s",
                        processed_studies,
                        expected_studies,
                        domain_code,
                        frequency,
                        metric_code,
                        horizon,
                    )
        completed = True
    finally:
        if completed:
            for stream in streams.values():
                stream.close()
        else:
            for stream in streams.values():
                if stream.writer is not None:
                    stream.writer.close()
                stream.tmp_path.unlink(missing_ok=True)

    summary_frame = pd.DataFrame(summaries)
    summary_frame["horizon"] = pd.array(summary_frame["horizon"], dtype="Int64")
    if (
        len(summary_frame) != expected_studies
        or summary_frame["study_id"].nunique() != expected_studies
    ):
        raise AssertionError(
            f"timing 研究笛卡尔积异常: rows={len(summary_frame)}, "
            f"unique={summary_frame['study_id'].nunique()}, expected={expected_studies}"
        )
    summary_path = output_dir / "summary.parquet"
    summary_tmp = summary_path.with_suffix(summary_path.suffix + ".tmp")
    summary_frame.to_parquet(summary_tmp, index=False)
    summary_tmp.replace(summary_path)
    _write_momentum_timing_report(summary_frame, output_dir / "MOMENTUM_TIMING_REPORT.md")

    manifest = {
        "schema_version": "1.4.0",
        "strategy_version": Strategy.version,
        "factor_pool_id": FACTOR_POOL_ID,
        "factor_count": len(FACTOR_POOL_CODES),
        "source_round": round_path.name,
        "domains": list(TIMING_STUDY_DOMAIN_CODES),
        "rebalance_frequencies": list(REBALANCE_FREQUENCIES),
        "lookback": "1_calendar_year_including_current",
        "percentile_method": "self_time_series_average_rank_pct",
        "signal_bins": list(TIMING_SIGNAL_BINS),
        "signal_labels": list(TIMING_SIGNAL_LABELS),
        "forward_return": "completed_next_execution_or_latest_mark_to_market_excess",
        "bucket_weighting": "equal_weight_all_valid_factors",
        "bucket_missing_policy": "independent_cash_zero_return",
        "monotonicity_sample": "complete_period_and_all_ten_buckets_active",
        "minimum_classification_periods": TIMING_MIN_CLASSIFICATION_PERIODS,
        "indicator_ic": _timing_indicator_ic_manifest(),
        "expected_studies": expected_studies,
        "actual_studies": int(len(summary_frame)),
        "source_sha256": {name: _sha256_file(path) for name, path in source_paths.items()},
        "row_counts": {
            **{name: stream.rows for name, stream in streams.items()},
            "summary": int(len(summary_frame)),
        },
        "classification_counts": {
            str(key): int(value)
            for key, value in summary_frame["classification"].value_counts().sort_index().items()
        },
        "result_start": (
            str(pd.to_datetime(summary_frame["first_exit_date"]).min().date())
            if summary_frame["first_exit_date"].notna().any()
            else None
        ),
        "result_end": (
            str(pd.to_datetime(summary_frame["last_exit_date"]).max().date())
            if summary_frame["last_exit_date"].notna().any()
            else None
        ),
    }
    manifest_path = output_dir / "manifest.json"
    manifest_tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    manifest_tmp.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    manifest_tmp.replace(manifest_path)
    return manifest


def build_momentum_timing_indicator_ic_artifact(round_dir: str | Path) -> dict[str, Any]:
    """只复用既有 sleeve/metric 产物增量生成日频指标 IC，不重算分档净值。"""
    round_path = Path(round_dir)
    results_dir = round_path / "results"
    source_paths = {
        "metric_cube": results_dir / "metric_cube.parquet",
        "holding_metric_cube": results_dir / "holding_market_metric_cube.parquet",
        "sleeve_nav": results_dir / "sleeve_nav.parquet",
        "ic_series": results_dir / "ic_series.parquet",
        "score_spearman": results_dir / "score_spearman.parquet",
    }
    missing = [str(path) for path in source_paths.values() if not path.exists()]
    if missing:
        raise FileNotFoundError(f"indicator IC 缺少源产物: {missing}")
    output_dir = results_dir / "momentum_timing"
    manifest_path = output_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"indicator IC 缺少 timing manifest: {manifest_path}")

    daily_metric_codes = tuple(
        code for code in metrics.keys() if metrics.get(code).scope == "daily_nav"
    )
    holding_metric_codes = tuple(
        code for code in metrics.keys() if metrics.get(code).scope == "daily_holdings"
    )
    horizons = tuple(
        int(value) for value in parameter_sets.resolve(PARAMETER_SET_ID)["metric_horizons"]
    )
    stream = _ParquetStream(output_dir / "indicator_ic.parquet")
    completed = False
    try:
        for domain_code, frequency, _sleeve, daily_forward, study_specs in _iter_timing_study_inputs(
            source_paths,
            daily_metric_codes=daily_metric_codes,
            holding_metric_codes=holding_metric_codes,
            horizons=horizons,
        ):
            for metric_code, horizon, metric_scope, values in study_specs:
                stream.append(
                    build_timing_indicator_ic(
                        values,
                        daily_forward,
                        domain_code=domain_code,
                        rebalance_frequency=frequency,
                        metric_code=metric_code,
                        horizon=horizon,
                        metric_scope=metric_scope,
                    )
                )
        completed = True
    finally:
        if completed:
            stream.close()
        else:
            if stream.writer is not None:
                stream.writer.close()
            stream.tmp_path.unlink(missing_ok=True)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["schema_version"] = "1.4.0"
    manifest["strategy_version"] = Strategy.version
    manifest["indicator_ic"] = _timing_indicator_ic_manifest()
    manifest["source_sha256"] = {
        name: _sha256_file(path) for name, path in source_paths.items()
    }
    manifest.setdefault("row_counts", {})["indicator_ic"] = int(stream.rows)
    manifest_tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    manifest_tmp.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    manifest_tmp.replace(manifest_path)
    return manifest


def build_round_artifacts(
    *,
    round_dir: str | Path,
    strategy_classes: Sequence[type[Strategy]],
    results: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """比较 top/bottom 候选并聚合注册池对应的研究期多头序列。"""
    import pyarrow as pa
    import pyarrow.parquet as pq

    round_path = Path(round_dir)
    output_dir = round_path / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "ic_summary.parquet").unlink(missing_ok=True)
    (output_dir / "score_spearman.parquet").unlink(missing_ok=True)
    result_by_code = {str(item["strategy_code"]): item for item in results}
    candidate_cells = [
        cls
        for cls in strategy_classes
        if cls.strategy_code.startswith("FDM_") and result_by_code.get(cls.strategy_code, {}).get("status") == "PASS"
    ]
    if not candidate_cells:
        raise RuntimeError("没有完成的 FDM 候选账户，无法生成研究产物")
    grouped: dict[tuple[str, str, str], dict[str, type[Strategy]]] = {}
    for cls in candidate_cells:
        key = (cls.factor_code, cls.domain_code, cls.rebalance_frequency)
        grouped.setdefault(key, {})[cls.candidate_side] = cls
    incomplete = [key for key, sides in grouped.items() if set(sides) != set(CANDIDATE_SIDES)]
    if incomplete:
        raise RuntimeError(f"top/bottom 候选不完整: {incomplete[:5]}")

    snapshot = build_registry_snapshot()
    (output_dir / "registry_snapshot.json").write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    eligibility_parts: list[pd.DataFrame] = []
    holding_parts: list[pd.DataFrame] = []
    nav_parts: list[pd.DataFrame] = []
    direction_rows: list[dict[str, Any]] = []
    ic_series_parts: list[pd.DataFrame] = []
    coverage_rows: list[dict[str, Any]] = []
    metric_path = output_dir / "metric_cube.parquet"
    metric_tmp = output_dir / "metric_cube.parquet.tmp"
    metric_tmp.unlink(missing_ok=True)
    metric_writer: pq.ParquetWriter | None = None
    try:
        for key in sorted(grouped):
            factor_code, domain_code, rebalance_frequency = key
            side_classes = grouped[key]
            side_navs: dict[str, pd.DataFrame] = {}
            side_final_nav: dict[str, float] = {}
            for side in CANDIDATE_SIDES:
                candidate_cls = side_classes[side]
                candidate_dir = round_path / "strategies" / candidate_cls.strategy_code
                candidate_nav = (
                    pd.read_csv(candidate_dir / "nav.csv", parse_dates=["date"]).set_index("date").sort_index()
                )
                side_navs[side] = candidate_nav
                final_value = pd.to_numeric(candidate_nav["unit_net_value"], errors="coerce").dropna()
                if final_value.empty:
                    raise RuntimeError(f"{candidate_cls.strategy_code} 候选净值为空")
                side_final_nav[side] = float(final_value.iloc[-1])
            selected_side = "top" if side_final_nav["top"] >= side_final_nav["bottom"] else "bottom"
            cls = side_classes[selected_side]
            resolved_window = dict(getattr(cls, "_resolved_backtest_window", {}) or {})
            cell_dir = round_path / "strategies" / cls.strategy_code
            eligibility = _normalize_eligibility_schema(pd.read_parquet(cell_dir / "eligibility.parquet"))
            holdings = pd.read_parquet(cell_dir / "sleeve_holdings.parquet")
            period_ic = pd.read_parquet(cell_dir / "period_ic.parquet")
            holdings["selected_side"] = selected_side
            eligibility_parts.append(eligibility)
            holding_parts.append(holdings)
            direction_rows.append(
                {
                    "factor": factor_code,
                    "domain": domain_code,
                    "rebalance_frequency": rebalance_frequency,
                    "top_final_nav": side_final_nav["top"],
                    "bottom_final_nav": side_final_nav["bottom"],
                    "selected_long_side": selected_side,
                    "selection_rule": "higher_full_sample_after_cost_nav",
                    "effective_start_date": resolved_window.get("start_date"),
                    "effective_end_date": resolved_window.get("end_date"),
                    "cutoff_reason": resolved_window.get("cutoff_reason"),
                }
            )

            nav = side_navs[selected_side].reset_index()
            benchmark = pd.read_csv(cell_dir / "benchmark_nav.csv", parse_dates=["date"])
            nav = nav.set_index("date").sort_index()
            benchmark = benchmark.set_index("date").sort_index()
            dates = pd.DatetimeIndex(nav.index).normalize()
            net_nav = pd.to_numeric(nav["unit_net_value"], errors="coerce")
            net_nav.index = dates
            index_nav = pd.to_numeric(benchmark["benchmark_nav"], errors="coerce").reindex(nav.index)
            index_nav.index = dates
            net_return = net_nav.pct_change(fill_method=None).fillna(0.0)
            index_return = index_nav.pct_change(fill_method=None).fillna(0.0)
            excess_return = net_return - index_return
            excess_nav = (1.0 + excess_return).cumprod()

            eligibility_indexed = eligibility.copy()
            eligibility_indexed["execution_date"] = pd.to_datetime(eligibility_indexed["execution_date"]).dt.normalize()
            eligibility_indexed = eligibility_indexed.set_index("execution_date")
            active = eligibility_indexed["active"].astype(float).reindex(dates).ffill().eq(1.0)

            nav_parts.append(
                pd.DataFrame(
                    {
                        "date": dates,
                        "factor": factor_code,
                        "domain": domain_code,
                        "rebalance_frequency": rebalance_frequency,
                        "selected_side": selected_side,
                        "net_nav": net_nav.to_numpy(),
                        "index_nav": index_nav.to_numpy(),
                        "excess_nav": excess_nav.to_numpy(),
                        "active": active.to_numpy(dtype=bool),
                    }
                )
            )
            metric_inputs = pd.DataFrame(
                {
                    "excess_return": excess_return,
                    "excess_nav": excess_nav,
                },
                index=dates,
            )
            cube = build_metric_cube(
                metric_inputs,
                active,
                factor_code=factor_code,
                domain_code=domain_code,
                rebalance_frequency=rebalance_frequency,
                selected_side=selected_side,
            )
            table = pa.Table.from_pandas(cube, preserve_index=False)
            if metric_writer is None:
                metric_writer = pq.ParquetWriter(metric_tmp, table.schema)
            metric_writer.write_table(table)

            ic_series_parts.append(period_ic)

            active_rows = eligibility[eligibility["active"].astype(bool)]
            coverage_rows.append(
                {
                    "strategy_code": cls.strategy_code,
                    "factor": factor_code,
                    "domain": domain_code,
                    "rebalance_frequency": rebalance_frequency,
                    "selected_side": selected_side,
                    "rows": int(len(eligibility)),
                    "active_rows": int(len(active_rows)),
                    "first_active": (
                        str(pd.to_datetime(active_rows["signal_date"]).min().date()) if len(active_rows) else None
                    ),
                    "last_active": (
                        str(pd.to_datetime(active_rows["signal_date"]).max().date()) if len(active_rows) else None
                    ),
                    "inactive_reasons": {
                        str(key): int(value)
                        for key, value in eligibility.loc[~eligibility["active"].astype(bool), "reason"]
                        .value_counts()
                        .items()
                    },
                    "end_date_policy": resolved_window.get("end_date_policy"),
                    "start_date_policy": resolved_window.get("start_date_policy"),
                    "factor_first_value_date": resolved_window.get("factor_first_value_date"),
                    "effective_start_date": resolved_window.get("start_date"),
                    "market_data_watermark": resolved_window.get("market_data_watermark"),
                    "factor_value_watermark": resolved_window.get("factor_value_watermark"),
                    "last_usable_signal_date": resolved_window.get("last_usable_signal_date"),
                    "natural_cycle_end": resolved_window.get("natural_cycle_end"),
                    "effective_end_date": resolved_window.get("end_date"),
                    "cutoff_reason": resolved_window.get("cutoff_reason"),
                }
            )
    finally:
        if metric_writer is not None:
            metric_writer.close()
    if not metric_tmp.exists():
        raise RuntimeError("metric cube 未写出")
    metric_tmp.replace(metric_path)

    pd.concat(eligibility_parts, ignore_index=True).to_parquet(output_dir / "eligibility.parquet", index=False)
    pd.concat(holding_parts, ignore_index=True).to_parquet(output_dir / "sleeve_holdings.parquet", index=False)
    pd.concat(nav_parts, ignore_index=True).to_parquet(output_dir / "sleeve_nav.parquet", index=False)
    pd.DataFrame(direction_rows).to_parquet(output_dir / "direction_selection.parquet", index=False)
    pd.concat(ic_series_parts, ignore_index=True).to_parquet(output_dir / "ic_series.parquet", index=False)
    eligibility_parts.clear()
    holding_parts.clear()
    nav_parts.clear()
    ic_series_parts.clear()
    score_spearman_rows = 0
    score_spearman_path = output_dir / "score_spearman.parquet"
    holding_market_manifest: dict[str, Any] | None = None
    timing_manifest: dict[str, Any] | None = None
    if len(grouped) == EXPECTED_SELECTED_CELLS:
        score_spearman_rows = _build_score_spearman_artifact(candidate_cells, score_spearman_path)
        holding_market_manifest = build_holding_market_metric_artifact(
            round_path,
            horizons=HOLDING_METRIC_HORIZONS,
        )
    coverage_payload = {
        "registry_snapshot_id": snapshot["registry_snapshot_id"],
        "end_date_policy": END_DATE_POLICY,
        "completed_candidates": len(candidate_cells),
        "expected_candidates": EXPECTED_CANDIDATE_ACCOUNTS,
        "completed_cells": len(grouped),
        "expected_cells": EXPECTED_SELECTED_CELLS,
        "score_spearman_rows": score_spearman_rows,
        "cells": coverage_rows,
    }
    (output_dir / "data_coverage.json").write_text(
        json.dumps(coverage_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if len(grouped) == EXPECTED_SELECTED_CELLS:
        timing_manifest = build_momentum_timing_artifacts(round_path)
    return {
        "completed_candidates": len(candidate_cells),
        "completed_cells": len(grouped),
        "metric_cube": str(metric_path),
        "holding_market_metric_cube": (
            str(output_dir / "holding_market_metric_cube.parquet")
            if holding_market_manifest is not None
            else None
        ),
        "score_spearman": str(score_spearman_path) if score_spearman_path.exists() else None,
        "holding_market_metrics": holding_market_manifest,
        "momentum_timing": timing_manifest,
        "registry_snapshot_id": snapshot["registry_snapshot_id"],
    }


def _publish_cell_strategy_classes() -> None:
    """把工厂类暴露给确定性 runner，使全部候选账户可被批量发现。"""
    for strategy_class in iter_cell_strategy_classes():
        globals()[strategy_class.__name__] = strategy_class


_publish_cell_strategy_classes()
