"""factor_standard 运维管线 — 基于 quant_core.factor 的标准因子运维.

★ 责任范围 (与 standard skill 责任分离):
    - standard skill (standardize.py): 固化 factor.py / 模型资产, 注册 StateIndex
    - factor_standard pipeline (本模块): 扫 standard → 写 StateIndex → 跑 FactorRunner → 落 cache 第三层
      → 用户显式要求时跑 score backtest / charts

★ 三个核心动作:
    - init_factor(factor_code): 注册标准包 + 首次落 cache + 首次回测图表
    - update_factor(factor_code): 增量更新 cache + 刷新回测图表
    - update_all(): 批量增量

★ 触发方式 (M2 当前态):
    - standardize.py 完成注册 StateIndex 后**自动**调 init_factor()
    - 用户手动调 cli.py 跑 update_factor / update_all

★ 触发方式 (M3+ 目标态, gateway 落地后):
    - gateway hook on StateIndex 变化 → init_factor
    - gateway cron 每日 matrix 更新后 → update_all
"""

from __future__ import annotations

import json
import logging
import os
import sys
from contextlib import contextmanager
from dataclasses import dataclass, fields, replace
from datetime import date, datetime, timezone
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

logger = logging.getLogger(__name__)


# Web Run 按钮触发的 pipeline 进度埋点 — 通过 env AQH_RUN_ID 单向透传, 不修改主流程签名.
# 缺 env 或模块不可用时静默, 保持本管线在 CLI / cron 场景的纯净.
def _matrix_storage_exists(matrix_name: str) -> bool:
    """base matrix 存在性 (目录式单日存储 + 迁移窗口旧单文件)。"""
    from quant_core.matrix import store

    root = _PROJECT_ROOT / ".data" / "matrix"
    return store.exists(store.matrix_dir(root, matrix_name)) or (root / f"{matrix_name}.parquet").exists()


def _emit_progress(step_key: str, message: str = "", *, payload: dict | None = None, increment: int = 1) -> None:
    run_id = os.environ.get("AQH_RUN_ID")
    if not run_id:
        return
    try:
        from quant_core.runtime import checkpoint
        checkpoint(run_id, step_key, message=message, payload=payload or {}, increment=increment)
    except Exception:  # noqa: BLE001 — 进度上报失败不应影响主流程
        pass

_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = Path(__file__).resolve().parents[4]

from quant_core.runtime.paths import factor_code_root, factor_result_root  # noqa: E402

_STANDARD_ROOT = factor_code_root()      # settings paths.factor.code 派生
_FACTOR_CACHE_ROOT = factor_result_root()  # settings paths.factor.result 派生

_DEFAULT_CLOSE_FIELD = "ricequant_cn_eq_stock_quote_1d_close"
_DEFAULT_SIZE_FIELD = "ricequant_cn_eq_stock_valuation_1d_market_cap"
_DEFAULT_ANALYSIS_NAME = "analysis"
_DEFAULT_ANALYSIS_POOLS = (
    "all_market",
    "000985.XSHG",
    "932000.INDX",
    "000852.XSHG",
    "000906.XSHG",
    "000905.XSHG",
    "000300.XSHG",
    "000016.XSHG",
    "000510.XSHG",
)
_DEFAULT_ANALYSIS_PERIODS = (5, 10, 20)
_DEFAULT_PREPROCESS_MODES = ("raw", "market_neutralized", "industry_neutralized", "neutralized")
_DEFAULT_LONG_METHODS = ("group_top", "top50", "top100")
_DEFAULT_LABEL_WINDOWS = ("1w", "1m", "1q", "half_year", "1y", "ytd", "3y")
_SHARED_BACKTEST_OUTPUT_ITEMS = {
    "coverage",
    "processed_score",
    "barra_correlation",
    "barra_regression",
    "autocorrelation",
}

_POOL_BENCHMARKS = {
    # 2026-09-18: wanda 单指数 matrix 已删, 改指同源全指数收盘矩阵 (含同一条 881001.WI)
    "all_market": {"benchmark": "881001.WI", "benchmark_field": "wind_cn_eq_index_1d_s_dq_close"},
    "000985.xshg": {"benchmark": "000985.SH", "benchmark_field": "ricequant_cn_eq_index_quote_1d_close"},
    "932000.indx": {"benchmark": "932000.INDX", "benchmark_field": "ricequant_cn_eq_index_quote_1d_close"},
    "000852.xshg": {"benchmark": "000852.SH", "benchmark_field": "ricequant_cn_eq_index_quote_1d_close"},
    "000906.xshg": {"benchmark": "000906.SH", "benchmark_field": "ricequant_cn_eq_index_quote_1d_close"},
    "000905.xshg": {"benchmark": "000905.SH", "benchmark_field": "ricequant_cn_eq_index_quote_1d_close"},
    "000300.xshg": {"benchmark": "000300.SH", "benchmark_field": "ricequant_cn_eq_index_quote_1d_close"},
    "000016.xshg": {"benchmark": "000016.SH", "benchmark_field": "ricequant_cn_eq_index_quote_1d_close"},
    "000510.xshg": {"benchmark": "000510.SH", "benchmark_field": "ricequant_cn_eq_index_quote_1d_close"},
}


@dataclass(frozen=True)
class FactorRunSpec:
    """标准因子一次运维计算的调度说明."""

    factor_code: str
    mode: str
    start: str
    end: str
    time_strategy: str = "latest"
    merge_cache: bool = False
    force: bool = False
    reason: str = ""
    model_plan: dict | None = None


@dataclass(frozen=True)
class FactorBacktestSpec:
    """标准因子 score 回测/图表落库参数.

    这里描述的是评估层参数, 不参与因子值计算。标准回测默认在评价层做
    IPO / ST / 停牌 / 不可交易剔除、截面去极值和标准化；raw 分支不做
    行业/市值中性化，market_neutralized 分支只做市值中性化，
    industry_neutralized 分支只做行业中性化，neutralized 分支额外做行业 + 市值中性化。
    """

    rebalance_period: int = 10
    rebalance_periods: tuple[int, ...] | str | None = _DEFAULT_ANALYSIS_PERIODS
    n_groups: int = 20
    entry_lag: int = 1
    fuzzy_rebalance_start: bool = False
    direction: str = "high"
    analysis_name: str = _DEFAULT_ANALYSIS_NAME
    pools: tuple[str, ...] | str | None = _DEFAULT_ANALYSIS_POOLS
    preprocess_modes: tuple[str, ...] | str | None = _DEFAULT_PREPROCESS_MODES
    long_methods: tuple[str, ...] | str | None = _DEFAULT_LONG_METHODS
    label_windows: tuple[str, ...] | str | None = _DEFAULT_LABEL_WINDOWS
    barra_fields: tuple[str, ...] | str | None = None
    output_items: tuple[str, ...] | str | None = None
    benchmark: str = "偏股混合基金指数"
    benchmark_field: str | None = None
    winsorize_sigma: float | None = 3.0
    standardize: str = "rank_pct"
    neutralize_industry: bool = False
    neutralize_size: bool = False
    industry_scheme: str | None = None
    industry_field: str | None = None
    size_field: str | None = None
    min_listing_days: int | None = 60
    exclude_st: bool = True
    exclude_suspended: bool = True
    exclude_untradeable: bool = True
    close_field: str | None = None
    adj_factor_field: str | None = None
    tradeable_field: str | None = None
    st_field: str | None = None
    suspended_field: str | None = None
    listed_date_field: str | None = None
    render_charts: bool = True
    write_legacy: bool = False
    write_processed_score: bool | None = None
    force: bool = False


def _safe_json(o):
    """JSON 序列化兼容 numpy / pandas / Path."""
    import numpy as np
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o) if not pd.isna(o) else None
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (pd.Timestamp, date, datetime)):
        return str(o)
    if isinstance(o, Path):
        return str(o)
    return str(o)


def _field_names_from_entry(entry: dict) -> set[str]:
    fields: set[str] = set()
    for dep in entry.get("matrix_inputs") or []:
        if isinstance(dep, dict) and dep.get("field"):
            fields.add(str(dep["field"]))
        elif isinstance(dep, str):
            fields.add(dep)
    return fields


def _json_dict(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value:
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _split_tuple(value: tuple | list | str | None, *, cast=str) -> tuple:
    if value is None:
        return ()
    if isinstance(value, str):
        raw = value.replace("|", ",").split(",")
    else:
        raw = list(value)
    out = []
    for item in raw:
        text = str(item).strip()
        if not text:
            continue
        out.append(cast(text))
    return tuple(out)


def _normalized_periods(spec: FactorBacktestSpec) -> tuple[int, ...]:
    periods = (
        _DEFAULT_ANALYSIS_PERIODS
        if spec.rebalance_periods is None
        else _split_tuple(spec.rebalance_periods, cast=int)
    )
    if not periods:
        periods = (int(spec.rebalance_period),)
    return tuple(dict.fromkeys(int(p) for p in periods if int(p) > 0))


def _normalized_pools(spec: FactorBacktestSpec) -> tuple[str, ...]:
    pools = _DEFAULT_ANALYSIS_POOLS if spec.pools is None else (_split_tuple(spec.pools, cast=str) or ("auto",))
    return tuple(dict.fromkeys(str(pool).strip().lower() for pool in pools if str(pool).strip()))


def _normalized_modes(spec: FactorBacktestSpec) -> tuple[str, ...]:
    modes = (
        _DEFAULT_PREPROCESS_MODES
        if spec.preprocess_modes is None
        else (_split_tuple(spec.preprocess_modes, cast=str) or ("raw",))
    )
    normalized = []
    for mode in modes:
        key = str(mode).strip().lower()
        if key in {"none", "original", "non_neutralized"}:
            key = "raw"
        if key in {"market", "market_neutral", "market_neutralized", "size", "size_neutral", "size_neutralized"}:
            key = "market_neutralized"
        if key in {"industry", "industry_neutral", "industry_neutralized"}:
            key = "industry_neutralized"
        if key in {
            "neutral",
            "neutralize",
            "neutralized_industry_size",
            "market_industry_neutralized",
            "size_industry_neutralized",
        }:
            key = "neutralized"
        if key not in {"raw", "market_neutralized", "industry_neutralized", "neutralized"}:
            raise ValueError(f"unsupported preprocess mode: {mode!r}")
        if key not in normalized:
            normalized.append(key)
    return tuple(normalized)


def _normalized_string_tuple(value: tuple | list | str | None, default: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(_split_tuple(value, cast=str) or default))


def _runner_price_fields_for_entry(entry: dict) -> dict[str, str]:
    """Choose FactorRunner price inputs from the standard factor's own data contract.

    FactorRunner and the standard pipeline default to RiceQuant close.  The
    factor's own dependency contract still wins so legacy packages with an
    explicit gild close can keep their historical pricing convention.
    """
    fields = _field_names_from_entry(entry)
    close_field = _DEFAULT_CLOSE_FIELD
    close_candidates = (
        "ricequant_cn_eq_stock_quote_1d_close",
        "gild_cn_eq_stock_quote_1d_close_price",
    )
    for candidate in close_candidates:
        if candidate in fields:
            close_field = candidate
            break
    else:
        suffix_matches = sorted(
            field
            for field in fields
            if field.endswith("_close") or field.endswith("_close_price")
        )
        if suffix_matches:
            close_field = suffix_matches[0]

    out = {"close_field": close_field}
    adj_candidates = (
        "ricequant_cn_eq_stock_quote_1d_adj_factor",
        "gild_cn_eq_stock_quote_1d_adj_factor",
    )
    for candidate in adj_candidates:
        if candidate in fields:
            out["adj_factor_field"] = candidate
            break
    return out


class FactorStandardPipeline:
    """标准因子运维管线."""

    def __init__(self, cache_root: Path | None = None):
        self.cache_root = cache_root or _FACTOR_CACHE_ROOT
        self.cache_root.mkdir(parents=True, exist_ok=True)

    # ----- StateIndex init -----

    def init_registry(self) -> dict:
        """扫描 factor/standard 并把标准因子基本信息落入 StateIndex SQLite."""
        from sqlalchemy.exc import OperationalError

        from quant_core.state_index.db import ensure_db
        from quant_core.state_index.scanner import scan_factor_standard

        ensure_db()
        try:
            count = scan_factor_standard()
        except OperationalError as exc:
            if "no such table: entity" not in str(exc):
                raise
            ensure_db()
            count = scan_factor_standard()
        _emit_progress(
            "init_factor:state_index_scanned",
            "标准因子基本信息已同步到 StateIndex",
            payload={"entity_count": count},
        )
        return {"status": "done", "entity_count": count}

    @staticmethod
    def _coerce_backtest_spec(spec: FactorBacktestSpec | dict | None) -> FactorBacktestSpec:
        if spec is None:
            return FactorBacktestSpec()
        if isinstance(spec, FactorBacktestSpec):
            return spec
        if isinstance(spec, dict):
            allowed = {item.name for item in fields(FactorBacktestSpec)}
            return FactorBacktestSpec(**{k: v for k, v in spec.items() if k in allowed})
        raise TypeError(f"unsupported backtest spec: {type(spec).__name__}")

    # ----- registry IO (StateIndex) -----

    def _load_registry(self) -> dict:
        """从 StateIndex 读取标准因子注册表."""
        from quant_core.state_index import query
        entities = query.list_entities("factor_standard", with_deps=True, active_only=True)
        factors = []
        for e in entities:
            dependencies = e.get("dependencies", [])
            matrix_inputs = [
                {"field": d["dep_code"], "window": d.get("window"), "dep_type": d.get("dep_type")}
                for d in dependencies
                if d.get("dep_type") == "matrix"
            ]
            upstream_factor_codes = [
                str(d["dep_code"]).upper()
                for d in dependencies
                if d.get("dep_type") == "factor"
            ]
            factors.append({
                "factor_code": e["entity_code"],
                "name": e["entity_code"].lower(),
                "display_name": e.get("display_name", ""),
                "category": (e.get("category") or "").lower(),
                "style": (e.get("category") or "").lower(),
                "origin": e.get("origin", ""),
                "standard_path": e.get("source_path", ""),
                "user": e.get("author", ""),
                "schedule": e.get("schedule", "0 21 * * *"),
                "lifecycle_state": e.get("lifecycle_state"),
                "incremental_ready": e.get("incremental_ready", True),
                "indicators": e.get("indicators", ["score", "ic", "groups"]),
                "matrix_inputs": matrix_inputs,
                "upstream_factor_codes": upstream_factor_codes,
                "model_artifacts": _json_dict(e.get("model_artifacts")),
                "model_update_policy": _json_dict(e.get("model_update_policy")),
                "audit_status": e.get("audit_status"),
                "validation_status": e.get("validation_status"),
            })
        return {"factors": factors}

    def _save_registry(self, reg: dict) -> None:
        pass

    def _find_entry(self, factor_code: str) -> dict | None:
        from quant_core.state_index import query
        entity = query.get_entity("factor_standard", factor_code.upper())
        if entity is None:
            return None
        dependencies = entity.get("dependencies", [])
        matrix_inputs = [
            {"field": d["dep_code"], "window": d.get("window"), "dep_type": d.get("dep_type")}
            for d in dependencies
            if d.get("dep_type") == "matrix"
        ]
        upstream_factor_codes = [
            str(d["dep_code"]).upper()
            for d in dependencies
            if d.get("dep_type") == "factor"
        ]
        entry = {
            "factor_code": entity["entity_code"],
            "name": entity["entity_code"].lower(),
            "display_name": entity.get("display_name", ""),
            "category": (entity.get("category") or "").lower(),
            "style": (entity.get("category") or "").lower(),
            "origin": entity.get("origin", ""),
            "standard_path": entity.get("source_path", ""),
            "user": entity.get("author", ""),
            "schedule": entity.get("schedule", "0 21 * * *"),
            "lifecycle_state": entity.get("lifecycle_state"),
            "incremental_ready": entity.get("incremental_ready", True),
            "indicators": entity.get("indicators", ["score", "ic", "groups"]),
            "matrix_inputs": matrix_inputs,
            "upstream_factor_codes": upstream_factor_codes,
            "model_artifacts": _json_dict(entity.get("model_artifacts")),
            "model_update_policy": _json_dict(entity.get("model_update_policy")),
            "audit_status": entity.get("audit_status"),
            "validation_status": entity.get("validation_status"),
        }
        return entry

    def _cache_dir_for(self, entry: dict) -> Path:
        """约定派生 cache 目录: paths.cache.factor/{style}/{factor_code_lower}/."""
        name = str(entry.get("factor_code") or entry.get("name") or "").lower()
        return self.cache_root / name   # result 域自 2026-09-18 起扁平

    @staticmethod
    def _withdrawn_reason(entry: dict) -> str:
        state = str(entry.get("lifecycle_state") or "").lower()
        if state in {"withdrawn", "retracted", "retired"}:
            return f"lifecycle_state={state}; standard factor withdrawn"
        return ""

    def _model_artifact_env_for(self, entry: dict, *, model_plan: dict | None = None) -> dict[str, str]:
        """把 cache 侧模型资产投影成因子运行环境变量."""
        payload = entry.get("model_artifacts") or {}
        if payload.get("type") != "torch_checkpoints":
            return {}
        if (payload.get("storage") or "package") != "cache":
            return {}
        rel = payload.get("cache_relative_path") or "artifacts/checkpoints"
        checkpoint_dir = self._cache_dir_for(entry) / rel
        env = {
            "AQH_MODEL_ARTIFACT_DIR": str(checkpoint_dir.parent),
            "AQH_RNN_CHECKPOINT_DIR": str(checkpoint_dir),
            "AQH_RNN_REQUIRE_CHECKPOINTS": "1",
            "AQH_RNN_RUNTIME_DIR": str(checkpoint_dir.parent / "logs"),
        }
        aliases = (model_plan or {}).get("model_year_aliases") or []
        if aliases:
            env["AQH_MODEL_YEAR_ALIAS"] = json.dumps(aliases, ensure_ascii=False)
        return env

    def _model_artifact_start_for(self, entry: dict) -> str | None:
        """Return the first date all declared model artifact groups can serve.

        Matrix coverage can begin years before a complex model has valid
        checkpoints. For cache initialization we should not plan scores before
        the model can legally infer; otherwise annual planners generate a large
        backlog of unintended training tasks.
        """
        artifacts = entry.get("model_artifacts") or {}
        if artifacts.get("type") != "torch_checkpoints":
            return None
        rel = artifacts.get("registry") or "artifacts/checkpoints/checkpoint_registry.json"
        registry_path = self._cache_dir_for(entry) / rel
        if not registry_path.exists():
            return None
        try:
            payload = json.loads(registry_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return None
        records = [r for r in (payload.get("records") or []) if isinstance(r, dict)]
        if not records:
            return None

        expected_seed_count = artifacts.get("expected_seed_count")
        if expected_seed_count is None:
            expected_seed_count = (entry.get("model_update_policy") or {}).get("resource_profile", {}).get(
                "expected_seed_count"
            )
        seeds = artifacts.get("seeds") or list(range(int(expected_seed_count or 0)))
        expected_seeds = {int(seed) for seed in seeds} if seeds else {0}
        datasets = [str(x) for x in (artifacts.get("datasets") or []) if str(x)] or sorted(
            {str(r.get("dataset") or "") for r in records}
        )
        modes = [str(x) for x in (artifacts.get("modes") or []) if str(x)] or sorted(
            {str(r.get("mode") or "") for r in records}
        )

        starts: list[pd.Timestamp] = []
        for dataset in datasets or [""]:
            for mode in modes or [""]:
                by_year: dict[int, list[dict]] = {}
                for rec in records:
                    if str(rec.get("dataset") or "") != dataset or str(rec.get("mode") or "") != mode:
                        continue
                    try:
                        year = int(rec.get("year"))
                        int(rec.get("seed"))
                    except (TypeError, ValueError):
                        continue
                    by_year.setdefault(year, []).append(rec)
                complete_years = []
                for year, year_records in by_year.items():
                    found_seeds = {int(r.get("seed")) for r in year_records}
                    if expected_seeds.issubset(found_seeds):
                        complete_years.append(year)
                if not complete_years:
                    return None
                first_year = min(complete_years)
                ready_values = []
                for rec in by_year[first_year]:
                    ready = (rec.get("metadata") or {}).get("ready_from")
                    if ready:
                        ready_values.append(pd.Timestamp(ready))
                starts.append(max(ready_values) if ready_values else pd.Timestamp(f"{first_year}-01-01"))
        if not starts:
            return None
        return max(starts).strftime("%Y-%m-%d")

    @staticmethod
    def _model_artifacts_have_version_gate(entry: dict) -> bool:
        """Whether model artifacts declare metadata/version gates for cache validity."""
        artifacts = entry.get("model_artifacts") or {}
        policy = entry.get("model_update_policy") or {}
        if artifacts.get("type") != "torch_checkpoints":
            return False
        return bool(
            artifacts.get("required_checkpoint_version")
            or artifacts.get("required_metadata_keys")
            or policy.get("required_checkpoint_version")
            or policy.get("required_metadata_keys")
        )

    @staticmethod
    def _model_artifact_declared_start_for(entry: dict) -> str | None:
        """Return the first declared serving year for a model factor.

        This is intentionally based on the package contract (StateIndex model_artifacts years),
        not on the existing checkpoint registry.  When checkpoint metadata
        gates change, old registries may be invalid and must not define the
        refresh boundary.
        """
        artifacts = entry.get("model_artifacts") or {}
        if artifacts.get("type") != "torch_checkpoints":
            return None
        years: list[int] = []
        for raw in artifacts.get("years") or []:
            try:
                years.append(int(raw))
            except (TypeError, ValueError):
                continue
        if not years:
            return None
        return f"{min(years)}-01-01"

    @staticmethod
    def _plan_item_years(items: list[dict]) -> set[int]:
        years: set[int] = set()
        for item in items or []:
            if not isinstance(item, dict):
                continue
            raw = item.get("year", item.get("score_year"))
            try:
                years.add(int(raw))
            except (TypeError, ValueError):
                continue
        return years

    def _stale_model_artifact_refresh_plan(
        self,
        entry: dict,
        factor_cls: type,
        *,
        dependency_end: str,
        last_date: str,
    ) -> tuple[str, dict] | None:
        """Plan a full model refresh when existing cache depends on stale artifacts.

        Normal incremental updates start at `last_date + 1`.  That is wrong
        when the standard package has raised its checkpoint metadata contract
        (for example a new universe policy) because the already cached score
        was produced by old weights.  In that case the model planner must look
        from the declared first model year and, if any missing/invalid model
        year overlaps the cached score period, block inference until those
        checkpoints are retrained.
        """
        if not self._model_artifacts_have_version_gate(entry):
            return None
        declared_start = self._model_artifact_declared_start_for(entry)
        if not declared_start or not dependency_end or not last_date:
            return None

        matrix_start, _ = self._resolve_matrix_time_range(factor_cls)
        full_start = declared_start
        if matrix_start:
            full_start = max(pd.Timestamp(matrix_start), pd.Timestamp(declared_start)).strftime("%Y-%m-%d")

        plan = self._plan_model_update_for(entry, full_start, dependency_end)
        if not plan or plan.get("status") not in {"requires_training", "blocked"}:
            return None

        try:
            cached_year = pd.Timestamp(last_date).year
        except Exception:  # noqa: BLE001
            return full_start, plan

        training_years = self._plan_item_years(plan.get("training_tasks") or [])
        blocked_years = self._plan_item_years(plan.get("blocked_ranges") or [])
        if any(year <= cached_year for year in training_years | blocked_years):
            return full_start, plan
        return None

    def _plan_model_update_for(self, entry: dict, start: str, end: str) -> dict | None:
        """生成模型类因子的权重/训练调度计划."""
        if not start or not end:
            return None
        from quant_core.runtime import plan_model_update

        plan = plan_model_update(
            factor_code=str(entry.get("factor_code") or ""),
            entry=entry,
            cache_dir=self._cache_dir_for(entry),
            start=start,
            end=end,
        )
        return plan.to_dict() if plan is not None else None

    def write_model_update_plan(self, factor_code: str, plan: dict) -> Path:
        """把模型调度计划落到 cache artifacts/plans, 供 Featurize/gateway 消费."""
        entry = self._find_entry(factor_code)
        if entry is None:
            raise KeyError(f"factor_code={factor_code!r} 不在 StateIndex")
        plans_dir = self._cache_dir_for(entry) / "artifacts" / "plans"
        plans_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = plans_dir / f"model_update_plan_{ts}.json"
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2, default=_safe_json), encoding="utf-8")
        return path

    @contextmanager
    def _temporary_env(self, updates: dict[str, str]):
        if not updates:
            yield
            return
        old = {key: os.environ.get(key) for key in updates}
        os.environ.update(updates)
        try:
            yield
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    # ----- 跨因子 DAG 检测 -----

    def _build_graph(self):
        """从 StateIndex 的 cache_inputs/cache_outputs 字段构跨因子 DAG.

        ★ 2026-05-12: 接入 quant_core.factor.dependency_graph 防"因子 A 的 cache
        是因子 B 的 input, 跨因子环"; init_factor 前自动跑.

        字段约定:
            cache_inputs:  [{user: str, factor_name: str, indicator: str}, ...]
            cache_outputs: 默认从 indicators 字段推 ({user, name, ind} for ind in indicators)
        """
        from quant_core.factor.dependency_graph import CacheRef, FactorDependencyGraph

        graph = FactorDependencyGraph()
        for entry in self.list_factors():
            code = entry.get("factor_code")
            if not code:
                continue
            in_refs = [
                CacheRef(user=c["user"], factor_name=c["factor_name"], indicator=c["indicator"])
                for c in (entry.get("cache_inputs") or [])
                if isinstance(c, dict) and all(k in c for k in ("user", "factor_name", "indicator"))
            ]
            # cache_outputs 推断: 每个 indicator 都是本因子产出
            user = entry.get("user", "")
            name = entry.get("name", "")
            indicators = entry.get("indicators") or ["score"]
            out_refs = [CacheRef(user=user, factor_name=name, indicator=ind) for ind in indicators]
            try:
                node = graph.add_factor(
                    code,
                    cache_inputs=in_refs,
                    cache_outputs=out_refs,
                    matrix_inputs=[m.get("field") for m in (entry.get("matrix_inputs") or []) if isinstance(m, dict)],
                    origin=entry.get("origin", "matrix_derived"),
                )
                node.factor_inputs = [str(c).upper() for c in (entry.get("upstream_factor_codes") or [])]
            except Exception as e:
                logger.warning(f"[_build_graph] add_factor({code}) 失败: {e}")
        return graph

    def assert_no_cross_factor_cycle(self) -> None:
        """跨因子环检测 — init_factor 前调."""
        graph = self._build_graph()
        graph.assert_no_cycle()

    # ----- 核心动作 -----

    def list_factors(self) -> list[dict]:
        """列出 registry 中所有标准因子."""
        return self._load_registry().get("factors", [])

    def _entry_by_code(self) -> dict[str, dict]:
        return {
            str(entry.get("factor_code")).upper(): entry
            for entry in self.list_factors()
            if entry.get("factor_code")
        }

    def dependency_layers(self, factor_codes: list[str] | None = None) -> list[list[str]]:
        """按 upstream_factor_codes 返回拓扑分层; 同层之间可并行."""
        entries = self._entry_by_code()
        selected = {str(c).upper() for c in factor_codes} if factor_codes else set(entries)
        unknown = selected - set(entries)
        if unknown:
            raise KeyError(f"未知 factor_code: {sorted(unknown)}")

        order = [str(e.get("factor_code")).upper() for e in self.list_factors() if str(e.get("factor_code")).upper() in selected]
        upstreams: dict[str, set[str]] = {}
        children: dict[str, set[str]] = {code: set() for code in selected}
        for code in selected:
            entry = entries[code]
            deps = {
                str(dep).upper()
                for dep in (entry.get("upstream_factor_codes") or [])
                if str(dep).upper() in selected
            }
            upstreams[code] = deps
            for dep in deps:
                children.setdefault(dep, set()).add(code)

        ready = [code for code in order if not upstreams[code]]
        layers: list[list[str]] = []
        visited: set[str] = set()
        while ready:
            layer = ready
            layers.append(layer)
            next_ready: list[str] = []
            for code in layer:
                visited.add(code)
                for child in sorted(children.get(code, set()), key=order.index):
                    upstreams[child].discard(code)
                    if not upstreams[child] and child not in visited and child not in next_ready:
                        next_ready.append(child)
            ready = next_ready

        if visited != selected:
            unresolved = sorted(selected - visited)
            raise RuntimeError(f"factor_standard 依赖图无法拓扑排序, 可能存在环: {unresolved}")
        return layers

    def dependency_index(self) -> dict:
        """生成 matrix/factor 依赖反查索引."""
        matrix_to_factors: dict[str, list[str]] = {}
        factor_to_consumers: dict[str, list[str]] = {}
        for entry in self.list_factors():
            code = str(entry.get("factor_code") or "").upper()
            if not code:
                continue
            for dep in entry.get("matrix_inputs") or []:
                if not isinstance(dep, dict) or not dep.get("field"):
                    continue
                matrix_to_factors.setdefault(str(dep["field"]), []).append(code)
            for upstream_code in entry.get("upstream_factor_codes") or []:
                factor_to_consumers.setdefault(str(upstream_code).upper(), []).append(code)
        return {
            "matrix_to_factors": {k: sorted(set(v)) for k, v in matrix_to_factors.items()},
            "factor_to_consumers": {k: sorted(set(v)) for k, v in factor_to_consumers.items()},
        }

    def affected_by_matrix(self, matrix_fields: list[str], *, include_transitive: bool = True) -> dict:
        """反查 matrix 更新会影响哪些 standard factor.

        matrix_fields 支持精确 matrix 名, 也支持与 Dependency.field 的 glob pattern 互相匹配。
        """
        index = self.dependency_index()
        direct: set[str] = set()
        for changed in matrix_fields:
            changed_str = str(changed)
            for dep_field, codes in index["matrix_to_factors"].items():
                if dep_field == changed_str or fnmatch(changed_str, dep_field) or fnmatch(dep_field, changed_str):
                    direct.update(codes)

        affected = set(direct)
        if include_transitive:
            queue = list(direct)
            consumers = index["factor_to_consumers"]
            while queue:
                code = queue.pop(0)
                for child in consumers.get(code, []):
                    if child not in affected:
                        affected.add(child)
                        queue.append(child)

        topo = [code for layer in self.dependency_layers() for code in layer]
        return {
            "matrix_fields": matrix_fields,
            "direct_factors": [code for code in topo if code in direct],
            "affected_factors": [code for code in topo if code in affected],
            "transitive": include_transitive,
        }

    def _resolve_matrix_time_range(self, factor_cls) -> tuple[str, str]:
        """从 factor.dependencies 字段在 matrix 中的实际覆盖范围算可执行 start/end.

        Returns: (start, end) — 所有 dependencies 字段都有数据的最大公共区间.
                 任一字段缺失返回 ("", "") → 调用方应 fallback 到 SPEC 区间或报错.
        """
        from quant_core.data.matrix import MatrixAdapter, MatrixCatalog
        from quant_core.factor.execute import _load_standard_trading_calendar, _should_ffill_on_calendar
        adapter = MatrixAdapter()
        cat = MatrixCatalog()
        dep_list = tuple(factor_cls.dependencies)
        calendar_dates: list[str] = []
        try:
            calendar_dates = _load_standard_trading_calendar(
                [str(dep.field if hasattr(dep, "field") else dep) for dep in dep_list],
                loader=lambda field_name: adapter.get_matrix(field_name, warn_stale=False),
                market=getattr(factor_cls, "market", None),
            )
        except Exception:  # noqa: BLE001
            calendar_dates = []
        entries_by_code = {
            str(e.get("factor_code")).upper(): e
            for e in self.list_factors()
            if e.get("factor_code")
        }

        starts: list[pd.Timestamp] = []
        all_starts: list[pd.Timestamp] = []
        all_ends: list[pd.Timestamp] = []
        regular_ends: list[pd.Timestamp] = []
        calendar_candidates: list[list[str]] = []
        dependency_windows: list[tuple[str, int, set[str]]] = []
        for dep in dep_list:
            field = dep.field if hasattr(dep, "field") else str(dep)
            field_code = str(field).upper()
            if field_code in entries_by_code and field_code != factor_cls.factor_code:
                df = self._load_cache_score_frame(entries_by_code[field_code])
                if df is None or len(df) == 0:
                    return "", ""
                s, e = self._index_time_bounds(df.index)
                if pd.isna(s) or pd.isna(e):
                    return "", ""
                idx_dates = self._normalized_index_dates(df.index)
                all_starts.append(s)
                starts.append(s)
                all_ends.append(e)
                regular_ends.append(e)
                calendar_candidates.append(idx_dates)
                dependency_windows.append((field, int(getattr(dep, "window", 1) or 1), set(idx_dates)))
                continue
            try:
                df = adapter.get_matrix(field)
            except FileNotFoundError:
                # 尝试短名 → unique_name 解析
                hits = cat.get_by_field(field)
                if not hits:
                    return "", ""
                try:
                    df = adapter.get_matrix(hits[0])
                except Exception:
                    return "", ""
            if df is None or len(df) == 0:
                return "", ""
            exec_df = self._as_execute_index_frame(df)
            s, e = self._index_time_bounds(exec_df.index)
            if pd.isna(s) or pd.isna(e):
                return "", ""
            idx_dates = self._normalized_index_dates(exec_df.index)
            all_starts.append(s)
            all_ends.append(e)
            is_resampled_special = bool(
                getattr(dep, "sparse_ffill", False)
                or getattr(dep, "as_industry_dummy", False)
                or getattr(dep, "calendar_fill_value", None) is not None
            )
            window_dates = idx_dates
            # execute_factor 会把低频 CQ/PIT 观测 as-of 到标准交易日历后再切 daily window。
            # 调度层必须使用同一语义，否则季度财务矩阵会被误判为 daily window 缺日期。
            if (not is_resampled_special) and calendar_dates and len(idx_dates) <= 200:
                try:
                    if _should_ffill_on_calendar(exec_df.index, calendar_dates):
                        start_s = s.strftime("%Y-%m-%d")
                        end_s = e.strftime("%Y-%m-%d")
                        window_dates = [d for d in calendar_dates if start_s <= d <= end_s]
                except Exception:  # noqa: BLE001
                    window_dates = idx_dates
            if not is_resampled_special:
                starts.append(s)
                regular_ends.append(e)
                calendar_candidates.append(window_dates)
                dependency_windows.append((field, int(getattr(dep, "window", 1) or 1), set(window_dates)))
        if not starts:
            starts = all_starts
        if not starts:
            return "", ""
        common_start = max(starts)
        # sparse_ffill / industry_dummy 会在 execute 中按目标交易日历 ffill,
        # 因此它们的最后一个稀疏观测不应把生产 end 截断到季度/行业调整日。
        common_end = min(regular_ends or all_ends)
        if pd.isna(common_start) or pd.isna(common_end):
            return "", ""
        if not calendar_candidates:
            return common_start.strftime("%Y-%m-%d"), common_end.strftime("%Y-%m-%d")

        available_dates = max(calendar_candidates, key=len)
        executable_start = self._first_executable_date(
            available_dates=available_dates,
            common_start=common_start.strftime("%Y-%m-%d"),
            common_end=common_end.strftime("%Y-%m-%d"),
            dependency_windows=dependency_windows,
            frequency=getattr(factor_cls, "frequency", None),
        )
        if not executable_start:
            return "", ""
        return executable_start, common_end.strftime("%Y-%m-%d")

    # 依赖边界离散容忍 (日): 超过该跨度才加载 factor 类用稀疏标志甄别
    _SPARSE_END_TOLERANCE_DAYS = 5
    # 原表空档核验只对这些低频 matrix 生效 (季报/年报/半年报/事件); 日频/静态/分钟一律不适用 —
    # 日频字段某天原表有行但该字段全空, 多是供应商当天未补齐, 不能当「无人报该科目」放行。
    _RAW_GAP_PROBE_FREQ_PREFIXES = ("1q", "1y", "event", "半年")
    # 原表文件过多时放弃核验 (保持旧行为), 避免调度层误扫大型日分区目录
    _RAW_GAP_PROBE_MAX_FILES = 400

    def _matrix_visibility_end(self, field: str, *, level_preference: str = "ann_date") -> pd.Timestamp | None:
        """matrix 数据可见性边界 = max(ann_date); 单层 index 取 max(index).

        ``level_preference='biz_date'`` 用于普通 Dependency 调度边界, 与
        execute_factor 当前 data_range_end 语义保持一致; ``ann_date`` 用于
        sparse/calendar 类依赖的可见性边界。只读 parquet 索引 (columns=[]),
        进程级缓存; 文件缺失返回 None。
        """
        cache = getattr(self, "_matrix_end_cache", None)
        if cache is None:
            cache = {}
            self._matrix_end_cache = cache
        cache_key = (field, level_preference)
        if cache_key in cache:
            return cache[cache_key]
        from quant_core.data.matrix import MatrixAdapter

        adapter = getattr(self, "_light_adapter", None)
        if adapter is None:
            adapter = MatrixAdapter()
            self._light_adapter = adapter
        end: pd.Timestamp | None = None
        from quant_core.data.matrix import store as matrix_store

        matrix_dir = matrix_store.matrix_dir(adapter.matrix_root, field)
        legacy_path = Path(adapter.matrix_root) / f"{field}.parquet"
        if matrix_dir.is_dir():
            end = matrix_store.watermark(matrix_dir)
        elif legacy_path.exists():
            try:
                idx = pd.read_parquet(legacy_path, columns=[]).index
                if isinstance(idx, pd.MultiIndex):
                    names = idx.names or []
                    if level_preference == "biz_date" and "biz_date" in names:
                        level = "biz_date"
                    elif "ann_date" in names:
                        level = "ann_date"
                    else:
                        level = (names or [None])[0]
                    values = pd.to_datetime(idx.get_level_values(level), errors="coerce")
                else:
                    values = pd.to_datetime(idx, errors="coerce")
                values = values[~pd.isna(values)]
                end = pd.Timestamp(values.max()) if len(values) else None
            except Exception:  # noqa: BLE001
                end = None
        cache[cache_key] = end
        return end

    def _score_cache_end(self, factor_code: str) -> pd.Timestamp | None:
        """上游因子 score cache 的可见边界 (只读 parquet 索引, 进程级缓存)."""
        cache = getattr(self, "_score_end_cache", None)
        if cache is None:
            cache = {}
            self._score_end_cache = cache
        key = str(factor_code).upper()
        if key in cache:
            return cache[key]
        end: pd.Timestamp | None = None
        entry = self._find_entry(factor_code)
        if entry is not None:
            path = self._cache_dir_for(entry) / "score.parquet"
            if path.exists():
                try:
                    idx = pd.read_parquet(path, columns=[]).index
                    if isinstance(idx, pd.MultiIndex):
                        level = "ann_date" if "ann_date" in (idx.names or []) else (idx.names or [None])[0]
                        values = pd.to_datetime(idx.get_level_values(level), errors="coerce")
                    else:
                        values = pd.to_datetime(idx, errors="coerce")
                    values = values[~pd.isna(values)]
                    end = pd.Timestamp(values.max()) if len(values) else None
                except Exception:  # noqa: BLE001
                    end = None
        cache[key] = end
        return end

    def invalidate_light_caches(self, factor_code: str | None = None) -> None:
        """增量执行后失效轻量边界缓存 (score 端点会随更新前移)."""
        if factor_code is None:
            self._score_end_cache = {}
            self._matrix_end_cache = {}
            self._raw_gap_end_cache = {}
            return
        cache = getattr(self, "_score_end_cache", None)
        if cache is not None:
            cache.pop(str(factor_code).upper(), None)

    def _sparse_dependency_fields(self, entry: dict) -> set[str]:
        """从 factor 类读取稀疏依赖字段 (sparse_ffill / industry_dummy / calendar_fill)."""
        try:
            classes = self._load_standard_classes(entry)
        except Exception:  # noqa: BLE001
            return set()
        if not classes:
            return set()
        sparse: set[str] = set()
        for dep in getattr(classes[0], "dependencies", ()) or ():
            field = dep.field if hasattr(dep, "field") else str(dep)
            if (
                getattr(dep, "sparse_ffill", False)
                or getattr(dep, "as_industry_dummy", False)
                or getattr(dep, "calendar_fill_value", None) is not None
            ):
                sparse.add(str(field))
        return sparse

    def _raw_gap_probe_spec(self, field: str) -> dict | None:
        """matrix 字段是否适用原表空档核验; 适用返回 {raw_dir, field, ann_col, recursive}.

        适用条件 (全部满足, 否则 None = 保持旧行为):
        声明式原表直译类 (未覆盖 build) + form OTV + 低频 (``_RAW_GAP_PROBE_FREQ_PREFIXES``)
        + fields_spec 声明 field 与公告日列 + loader.dropna_subset 含该字段 (matrix 只存非空行)
        + raw_cache_dir 目录存在。进程级缓存。
        """
        cache = getattr(self, "_raw_gap_spec_cache", None)
        if cache is None:
            cache = {}
            self._raw_gap_spec_cache = cache
        if field in cache:
            return cache[field]
        spec: dict | None = None
        try:
            from quant_core.matrix.base import BaseMatrix
            from quant_core.matrix.matrix_class_registry import resolve_matrix_class
            from quant_core.runtime.paths import data_root

            cls = resolve_matrix_class(field)
            if cls is not None and cls.matrix_name == field and cls.build is BaseMatrix.build:
                freq = str(getattr(cls, "frequency", "") or "").strip().lower()
                fields_spec = dict(getattr(cls, "fields_spec", {}) or {})
                loader = dict(getattr(cls, "loader", {}) or {})
                column = fields_spec.get("field")
                ann_col = fields_spec.get("ann_date_col") or fields_spec.get("date_col")
                raw_cache_dir = str(getattr(cls, "raw_cache_dir", "") or "")
                if (
                    str(getattr(cls, "form", "")).upper() == "OTV"
                    and freq.startswith(self._RAW_GAP_PROBE_FREQ_PREFIXES)
                    and column
                    and ann_col
                    and column in tuple(loader.get("dropna_subset") or ())
                    and raw_cache_dir
                ):
                    raw_dir = data_root() / "raw" / raw_cache_dir
                    if raw_dir.is_dir():
                        spec = {
                            "raw_dir": raw_dir,
                            "field": str(column),
                            "ann_col": str(ann_col),
                            "recursive": bool(loader.get("recursive", False)),
                        }
        except Exception:  # noqa: BLE001 — 类解析失败一律回到旧行为
            spec = None
        cache[field] = spec
        return spec

    def _raw_gap_end(self, field: str, field_end: pd.Timestamp) -> tuple[pd.Timestamp | None, str]:
        """低频原表直译字段的有效水位 (原表空档核验).

        这类 matrix 只存该字段非空的行, 一段时间没有公司披露该科目时水位就停住,
        但 matrix 内容与原表一致 (例: 「短期债务」10-27 后原表 7,916 条资产负债表公告全空)。
        只读原表的公告日列 + 该字段列:
        - (field_end, 原表最新公告日] 内该字段无非空值 → 返回原表最新公告日 (matrix 已完整)
        - 有非空值 → None (matrix 确实未更新, 保持卡住)
        不参考同源兄弟 matrix 的水位: 兄弟更新过不代表本字段更新过。
        Returns: (有效水位 | None, 说明)
        """
        cache = getattr(self, "_raw_gap_end_cache", None)
        if cache is None:
            cache = {}
            self._raw_gap_end_cache = cache
        lo = pd.Timestamp(field_end).normalize()
        key = (field, lo)
        if key in cache:
            return cache[key]
        spec = self._raw_gap_probe_spec(field)
        if spec is None:
            cache[key] = (None, "不适用原表空档核验")
            return cache[key]
        import pyarrow.parquet as pq

        raw_dir: Path = spec["raw_dir"]
        pattern = raw_dir.rglob("*.parquet") if spec["recursive"] else raw_dir.glob("*.parquet")
        files = sorted(f for f in pattern if f.is_file())
        if not files or len(files) > self._RAW_GAP_PROBE_MAX_FILES:
            cache[key] = (None, f"原表文件数 {len(files)} 不在核验范围")
            return cache[key]
        raw_end: pd.Timestamp | None = None
        n_new = 0
        try:
            # 原表可能按报告期分区 (旧年份文件里也有新公告日的修订版本), 必须扫全部文件
            for path in files:
                names = set(pq.read_schema(path).names)
                if spec["ann_col"] not in names:
                    continue
                columns = [spec["ann_col"]] + ([spec["field"]] if spec["field"] in names else [])
                frame = pq.read_table(path, columns=columns).to_pandas()
                ann = pd.to_datetime(frame[spec["ann_col"]], errors="coerce").dt.normalize()
                file_end = ann.max()
                if pd.notna(file_end) and (raw_end is None or file_end > raw_end):
                    raw_end = pd.Timestamp(file_end)
                if spec["field"] in frame.columns:
                    n_new += int(((ann > lo) & frame[spec["field"]].notna()).sum())
        except Exception as exc:  # noqa: BLE001
            cache[key] = (None, f"原表读取失败: {exc}")
            return cache[key]
        if n_new > 0:
            cache[key] = (None, f"原表 {lo.date()} 后有 {n_new} 条非空值, matrix 未更新")
        elif raw_end is None or raw_end <= lo:
            cache[key] = (None, "原表无更晚公告")
        else:
            cache[key] = (raw_end, f"原表 {lo.date()}~{raw_end.date()} 该字段无非空值")
        return cache[key]

    def _dependency_end_light(self, entry: dict) -> tuple[str, str]:
        """轻量解析增量 dependency_end, 不加载矩阵数据本体.

        end = min over 依赖可见边界 (matrix: max(ann_date); 上游因子: score max)。
        依赖缺失 → ("", 原因) — 调用方应 blocked, 禁止 fallback 到 today()。
        依赖边界离散超容忍时, 用 Dependency 稀疏标志剔除低频快照依赖再取 min,
        避免行业/静态快照截断日频因子; 仍落后的低频原表直译字段 (季报科目等)
        走原表空档核验 (``_raw_gap_end``), 无新值则水位抬到原表最新公告日。
        抬升明细记入 ``self._dependency_end_notes[factor_code]`` 供计划理由展示。
        Returns: (end_str | "", reason)
        """
        notes_by_code = getattr(self, "_dependency_end_notes", None)
        if notes_by_code is None:
            notes_by_code = {}
            self._dependency_end_notes = notes_by_code
        factor_key = str(entry.get("factor_code") or "").upper()
        notes_by_code.pop(factor_key, None)
        sparse_fields = self._sparse_dependency_fields(entry)
        ends: dict[str, pd.Timestamp] = {}
        missing: list[str] = []
        for item in entry.get("matrix_inputs") or []:
            field = str(item.get("field") or "")
            if not field:
                continue
            end = self._matrix_visibility_end(
                field,
                level_preference="ann_date" if field in sparse_fields else "biz_date",
            )
            if end is None:
                missing.append(field)
            else:
                ends[field] = end
        for upstream in entry.get("upstream_factor_codes") or []:
            code = str(upstream).upper()
            if code == str(entry.get("factor_code") or "").upper():
                continue
            end = self._score_cache_end(code)
            if end is None:
                missing.append(f"factor:{code}")
            else:
                ends[f"factor:{code}"] = end
        if missing:
            return "", f"依赖缺失无法解析水位: {sorted(missing)}"
        if not ends:
            return "", "无 matrix/factor 依赖, 无法解析水位"
        max_end = max(ends.values())
        min_end = min(ends.values())
        tolerance = pd.Timedelta(days=self._SPARSE_END_TOLERANCE_DAYS)
        if (max_end - min_end) > tolerance:
            regular = {f: ts for f, ts in ends.items() if f not in sparse_fields}
            if regular:
                ends = regular
            notes: list[str] = []
            for field, ts in list(ends.items()):
                if field.startswith("factor:") or (max_end - ts) <= tolerance:
                    continue
                lifted, why = self._raw_gap_end(field, ts)
                if lifted is not None and lifted > ts:
                    ends[field] = lifted
                    notes.append(f"{field} {ts.date()}→{lifted.date()} ({why})")
            if notes:
                notes_by_code[factor_key] = notes
        return min(ends.values()).strftime("%Y-%m-%d"), ""

    def _cache_score_time_range(self, entry: dict) -> tuple[pd.Timestamp, pd.Timestamp]:
        df = self._load_cache_score_frame(entry)
        if df is not None and len(df):
            return self._index_time_bounds(df.index)
        return pd.NaT, pd.NaT

    @staticmethod
    def _score_path_candidates(cache_dir: Path) -> list[Path]:
        score = cache_dir / "score.parquet"
        candidates = [score] if score.exists() else []
        conflict_paths = sorted(
            cache_dir.glob("score.parquet.conflict*"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        candidates.extend(path for path in conflict_paths if path not in candidates)
        return candidates

    @classmethod
    def _read_score_frame_from_dir(cls, cache_dir: Path) -> pd.DataFrame | None:
        for score_path in cls._score_path_candidates(cache_dir):
            df = pd.read_parquet(score_path)
            if len(df):
                return df
        return None

    def _load_cache_score_frame(self, entry: dict, *, allow_synthetic_range: bool = True) -> pd.DataFrame | None:
        cache_dir = self._cache_dir_for(entry)
        df = self._read_score_frame_from_dir(cache_dir)
        if df is not None:
            return df
        if not allow_synthetic_range:
            return None
        sub_ranges = []
        if cache_dir.exists():
            for sub in cache_dir.iterdir():
                if not sub.is_dir():
                    continue
                df = self._read_score_frame_from_dir(sub)
                if df is not None:
                    sub_ranges.append(df)
        if not sub_ranges:
            return None
        starts = [self._index_time_bounds(df.index)[0] for df in sub_ranges]
        ends = [self._index_time_bounds(df.index)[1] for df in sub_ranges]
        common_start = max(starts)
        common_end = min(ends)
        if pd.isna(common_start) or pd.isna(common_end):
            return None
        # 仅用于调度边界, 不要求跨多 class cache 对齐列。
        return pd.DataFrame(index=pd.date_range(common_start, common_end, freq="D"))

    def _make_standard_data_loader(self):
        from quant_core.factor.runner import make_loader

        base_loader = make_loader(stage="standard")
        entries_by_code = {
            str(e.get("factor_code")).upper(): e
            for e in self.list_factors()
            if e.get("factor_code")
        }

        def loader(field: str) -> pd.DataFrame:
            try:
                return base_loader(field)
            except FileNotFoundError:
                entry = entries_by_code.get(str(field).upper())
                if entry is None:
                    raise
                df = self._load_cache_score_frame(entry, allow_synthetic_range=False)
                if df is None or len(df) == 0:
                    raise
                return df

        for attr in ("_aqh_matrix_root", "_aqh_code_style", "_aqh_matrix_adapter"):
            if hasattr(base_loader, attr):
                setattr(loader, attr, getattr(base_loader, attr))
        return loader

    @staticmethod
    def _as_execute_index_frame(df: pd.DataFrame) -> pd.DataFrame:
        """按 execute.py 的日频依赖加载语义规整 index, 供调度做一致判断."""
        out = df
        if isinstance(out.index, pd.MultiIndex) and out.index.nlevels == 2:
            ann_level = "ann_date" if "ann_date" in out.index.names else 0
            out = out.reset_index(level=ann_level, drop=True)
            out = out[~out.index.duplicated(keep="last")]
        return out

    @staticmethod
    def _normalized_index_dates(index) -> list[str]:
        if isinstance(index, pd.MultiIndex):
            level_name = "biz_date" if "biz_date" in index.names else index.names[-1]
            values = pd.to_datetime(index.get_level_values(level_name), errors="coerce")
        else:
            values = pd.to_datetime(index, errors="coerce")
        values = values[~pd.isna(values)]
        return sorted({pd.Timestamp(v).strftime("%Y-%m-%d") for v in values})

    @staticmethod
    def _first_executable_date(
        *,
        available_dates: list[str],
        common_start: str,
        common_end: str,
        dependency_windows: list[tuple[str, int, set[str]]],
        frequency: str | None,
    ) -> str:
        """找第一个所有依赖 window 都能完整 `.loc[dates]` 的调仓日."""
        from quant_core.factor.execute import _filter_rebal_dates

        dates = sorted({str(d)[:10] for d in available_dates})
        candidates = [d for d in dates if common_start <= d <= common_end]
        if not candidates:
            return ""
        candidates = _filter_rebal_dates(candidates, frequency)
        pos = {d: i for i, d in enumerate(dates)}
        for current in candidates:
            current_pos = pos.get(current)
            if current_pos is None:
                continue
            ok = True
            for _field, window, dep_dates in dependency_windows:
                window = max(int(window or 1), 1)
                start_pos = max(0, current_pos - window + 1)
                required = dates[start_pos: current_pos + 1]
                if any(d not in dep_dates for d in required):
                    ok = False
                    break
            if ok:
                return current
        return ""

    @staticmethod
    def _index_time_bounds(index) -> tuple[pd.Timestamp, pd.Timestamp]:
        """从普通 Index / MultiIndex 中取时间覆盖边界."""
        if isinstance(index, pd.MultiIndex):
            level_name = "biz_date" if "biz_date" in index.names else index.names[-1]
            values = pd.to_datetime(index.get_level_values(level_name), errors="coerce")
        else:
            values = pd.to_datetime(index, errors="coerce")
        values = values[~pd.isna(values)]
        if len(values) == 0:
            return pd.NaT, pd.NaT
        return pd.Timestamp(values.min()), pd.Timestamp(values.max())

    def _load_standard_classes(self, entry: dict):
        standard_path = _PROJECT_ROOT / entry["standard_path"]
        factor_py = standard_path / "factor.py"
        if not factor_py.exists():
            raise FileNotFoundError(f"factor.py 不存在: {factor_py}")
        from quant_core.factor import load_factor_classes

        return load_factor_classes(str(factor_py))

    def plan_update(self, factor_code: str, _seen: set[str] | None = None) -> FactorRunSpec:
        """根据 cache 边界和 matrix 水位生成增量调度计划."""
        entry = self._find_entry(factor_code)
        if entry is None:
            return FactorRunSpec(factor_code, "failed", "", "", reason="not_registered")
        withdrawn_reason = self._withdrawn_reason(entry)
        if withdrawn_reason:
            return FactorRunSpec(factor_code, "blocked", "", "", reason=withdrawn_reason)
        if entry.get("incremental_ready") is False:
            cache_dir = self._cache_dir_for(entry)
            if (cache_dir / "score.parquet").exists():
                return FactorRunSpec(
                    factor_code,
                    "skip",
                    "",
                    "",
                    reason="incremental_ready=false; score-only 因子由外部 seed 维护",
                )
            return FactorRunSpec(
                factor_code,
                "blocked",
                "",
                "",
                reason="incremental_ready=false 且无 score cache; 需通过 third_party_score 标准化入口 seed",
            )
        seen = set(_seen or set())
        code_upper = str(entry.get("factor_code") or factor_code).upper()
        if code_upper in seen:
            return FactorRunSpec(factor_code, "failed", "", "", reason=f"upstream cycle detected at {code_upper}")
        seen.add(code_upper)

        upstream_blockers: list[str] = []
        for upstream in entry.get("upstream_factor_codes") or []:
            upstream_code = str(upstream).upper()
            if upstream_code == code_upper:
                continue
            upstream_spec = self.plan_update(upstream_code, _seen=seen)
            if upstream_spec.mode != "skip":
                upstream_blockers.append(f"{upstream_code}:{upstream_spec.mode}")
        if upstream_blockers:
            return FactorRunSpec(
                factor_code,
                "blocked",
                "",
                "",
                reason=f"上游因子需先更新或补训练: {sorted(upstream_blockers)}",
            )

        cache_dir = self._cache_dir_for(entry)

        # 从 StateIndex 读取运行状态
        from quant_core.state_index import query as sq
        si_entity = sq.get_entity("factor_standard", factor_code.upper())
        si_last_date = si_entity.get("last_date") if si_entity else None

        # score cache 存在但 StateIndex 缺运行记录 → 自动修复注册, 不静默 fallback 全量 init
        if not si_last_date and (cache_dir / "score.parquet").exists():
            repair = self.repair_cache_registry(factor_code)
            if repair.get("status") == "done":
                logger.info(f"[plan_update] {factor_code} StateIndex 运行记录缺失, 已从 score.parquet 自动修复")
                si_entity = sq.get_entity("factor_standard", factor_code.upper())
                si_last_date = si_entity.get("last_date") if si_entity else None

        if not si_last_date:
            classes = self._load_standard_classes(entry)
            start, end = self._resolve_matrix_time_range(classes[0]) if classes else ("", "")
            model_start = self._model_artifact_start_for(entry)
            if start and model_start:
                start = max(pd.Timestamp(start), pd.Timestamp(model_start)).strftime("%Y-%m-%d")
            model_plan = self._plan_model_update_for(entry, start, end)
            if model_plan and model_plan.get("status") in {"requires_training", "blocked"}:
                return FactorRunSpec(
                    factor_code,
                    str(model_plan.get("status")),
                    start,
                    end,
                    reason=f"model artifacts {model_plan.get('status')}",
                    model_plan=model_plan,
                )
            return FactorRunSpec(
                factor_code,
                "init",
                start,
                end,
                force=False,
                merge_cache=False,
                reason="cache not initialized",
                model_plan=model_plan,
            )

        last_date = si_last_date
        if not last_date:
            classes = self._load_standard_classes(entry)
            start, end = self._resolve_matrix_time_range(classes[0]) if classes else ("", "")
            model_start = self._model_artifact_start_for(entry)
            if start and model_start:
                start = max(pd.Timestamp(start), pd.Timestamp(model_start)).strftime("%Y-%m-%d")
            model_plan = self._plan_model_update_for(entry, start, end)
            if model_plan and model_plan.get("status") in {"requires_training", "blocked"}:
                return FactorRunSpec(
                    factor_code,
                    str(model_plan.get("status")),
                    start,
                    end,
                    reason=f"model artifacts {model_plan.get('status')}",
                    model_plan=model_plan,
                )
            return FactorRunSpec(factor_code, "init", start, end, reason="cache last_date missing", model_plan=model_plan)

        # 增量分支: 轻量 dependency_end (只读 parquet 索引 + 进程级缓存, 不加载矩阵全量)。
        # 解析失败必须 blocked — 禁止 fallback 到 today(), 否则伪造超过实际数据的水位
        # (历史 bug: UMR_6M 计划区间 [06-05, 06-12] 实际数据止于 06-04 → calc 报无可用交易日)。
        dependency_end, end_reason = self._dependency_end_light(entry)
        lift_notes = (getattr(self, "_dependency_end_notes", None) or {}).get(str(factor_code).upper()) or []
        lift_suffix = f"; 稀疏字段原表核验抬升: {'; '.join(lift_notes)}" if lift_notes else ""
        if not dependency_end:
            return FactorRunSpec(
                factor_code,
                "blocked",
                "",
                "",
                reason=end_reason or "dependency_end 无法解析",
            )
        refresh_plan = None
        if self._model_artifacts_have_version_gate(entry):
            classes = self._load_standard_classes(entry)
            refresh_plan = (
                self._stale_model_artifact_refresh_plan(
                    entry,
                    classes[0],
                    dependency_end=dependency_end,
                    last_date=str(last_date),
                )
                if classes
                else None
            )
        if refresh_plan:
            refresh_start, model_plan = refresh_plan
            return FactorRunSpec(
                factor_code,
                str(model_plan.get("status")),
                refresh_start,
                dependency_end,
                reason=f"model artifacts require full refresh ({model_plan.get('status')})",
                model_plan=model_plan,
            )
        start = (pd.Timestamp(last_date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        if pd.Timestamp(start) > pd.Timestamp(dependency_end):
            return FactorRunSpec(
                factor_code,
                "skip",
                start,
                dependency_end,
                reason=f"cache 已最新 ({last_date} >= dependency_end {dependency_end}){lift_suffix}",
            )
        model_plan = self._plan_model_update_for(entry, start, dependency_end)
        if model_plan and model_plan.get("status") in {"requires_training", "blocked"}:
            return FactorRunSpec(
                factor_code,
                str(model_plan.get("status")),
                start,
                dependency_end,
                reason=f"model artifacts {model_plan.get('status')}",
                model_plan=model_plan,
            )
        return FactorRunSpec(
            factor_code,
            "update",
            start,
            dependency_end,
            force=True,
            merge_cache=True,
            reason=f"cache {last_date} → dependency {dependency_end}{lift_suffix}",
            model_plan=model_plan,
        )

    def init_factor(
        self,
        factor_code: str,
        *,
        start: str | None = None,
        end: str | None = None,
        force: bool = False,
        merge: bool = False,
        time_strategy: str = "latest",
        model_plan: dict | None = None,
        run_backtest: bool = False,
        backtest_spec: FactorBacktestSpec | dict | None = None,
        artifacts: str | list[str] | tuple[str, ...] | dict[str, Any] | None = None,
    ) -> dict:
        """初始化标准因子第三层产物.

        Args:
            factor_code: registry 中的 factor_code
            start/end: 显式指定区间 (优先级最高); 任一为空走 time_strategy 推断
            force: 已有 cache 时是否覆盖
            time_strategy:
                - "latest" (默认): 用 matrix 数据实际覆盖范围 (突破研报窗口, 生产管线默认)
                - "spec": 用 SPEC.md §2.1 start_date_repro/end_date_repro (回测对齐)

            run_backtest: 是否在 score 落库后刷新标准 score 回测与 charts; 默认 False, 只维护 raw score
            backtest_spec: score 回测参数, 默认走 FactorBacktestSpec
            artifacts: 可选 ``COMMAND:VALUE`` 手工调度指令, 传给 factor.py handle_artifacts

        Returns: {"status": "done"|"skipped"|"failed", "cache_dir": str, "factors": {...}}
        """
        _emit_progress("init_factor:start", f"init_factor {factor_code}", payload={"factor_code": factor_code})
        self.init_registry()
        entry = self._find_entry(factor_code)
        if entry is None:
            return {"status": "failed", "error": f"factor_code={factor_code!r} 不在 StateIndex"}
        withdrawn_reason = self._withdrawn_reason(entry)
        if withdrawn_reason:
            return {"status": "blocked", "error": withdrawn_reason}
        backtest_spec_obj = self._coerce_backtest_spec(backtest_spec)
        from quant_core.factor import parse_factor_artifact_commands
        artifact_commands, artifact_raw = parse_factor_artifact_commands(artifacts)
        has_artifacts = bool(artifact_commands)

        # ★ 2026-05-12: 跨因子 DAG 检测 (防 A→B→A 环)
        try:
            self.assert_no_cross_factor_cycle()
            _emit_progress("init_factor:dag_ok", "跨因子 DAG 检测通过")
        except Exception as e:
            return {"status": "failed", "error": f"跨因子 DAG 环检测失败: {e}"}

        cache_dir = self._cache_dir_for(entry)
        if entry.get("origin") == "third_party_score":
            if (cache_dir / "score.parquet").exists():
                backtest_result = None
                if run_backtest:
                    backtest_result = self.run_factor_backtest(
                        factor_code,
                        backtest_spec=backtest_spec_obj,
                        force=backtest_spec_obj.force,
                    )
                return {
                    "status": "skipped",
                    "cache_dir": str(cache_dir),
                    "reason": "third_party_score cache is source of truth; FactorRunner recompute disabled",
                    "backtest": backtest_result,
                }
            return {
                "status": "failed",
                "cache_dir": str(cache_dir),
                "error": "third_party_score 需要通过标准化入口提供 source score seed, 不能用 init_factor 重算",
            }
        if cache_dir.exists() and (cache_dir / "score.parquet").exists() and not force and not merge and not has_artifacts:
            logger.info(f"[init_factor] {factor_code} cache 已存在, 跳过 (--force 覆盖)")
            backtest_result = None
            if run_backtest:
                backtest_result = self.run_factor_backtest(
                    factor_code,
                    backtest_spec=backtest_spec_obj,
                    force=backtest_spec_obj.force,
                )
            return {
                "status": "skipped",
                "cache_dir": str(cache_dir),
                "reason": "cache exists",
                "backtest": backtest_result,
            }

        standard_path = _PROJECT_ROOT / entry["standard_path"]
        factor_py = standard_path / "factor.py"
        if not factor_py.exists():
            return {"status": "failed", "error": f"factor.py 不存在: {factor_py}"}
        if time_strategy == "spec" and (not start or not end):
            return {
                "status": "failed",
                "error": (
                    "time_strategy='spec' 已迁移到 skill 参数解析层; "
                    "factor_standard pipeline / FactorRunner 不再读取 SPEC.md, 请显式传 start/end。"
                ),
            }

        # 走 FactorRunner.run 跑因子值 (start/end 必须由 pipeline 推断或调用方显式传入)
        from quant_core.factor import FactorRunner, load_factor_classes

        artifact_env = self._model_artifact_env_for(entry, model_plan=model_plan)
        with self._temporary_env(artifact_env):
            classes = load_factor_classes(str(factor_py))
            _emit_progress("init_factor:classes_loaded",
                           f"加载 {len(classes)} 个 Factor 类", payload={"count": len(classes)})
            runner = FactorRunner(**_runner_price_fields_for_entry(entry))
            # ★ standard 模式 loader: 自动识别 factor_code vs matrix 名，并兼容历史 conflict score cache。
            loader = self._make_standard_data_loader()
            cache_dir.mkdir(parents=True, exist_ok=True)

            all_results = {}
            backtest_results = {}
            run_starts: list[str] = []
            run_ends: list[str] = []
            for cls in classes:
                # ★ 2026-05-12: time_strategy 解析 — 突破研报窗口跑 matrix 全量
                run_start, run_end = start or "", end or ""
                if not (run_start and run_end):
                    if time_strategy == "latest":
                        auto_start, auto_end = self._resolve_matrix_time_range(cls)
                        model_start = (
                            self._model_artifact_start_for(entry)
                            or self._model_artifact_declared_start_for(entry)
                        )
                        if auto_start and model_start:
                            auto_start = max(
                                pd.Timestamp(auto_start),
                                pd.Timestamp(model_start),
                            ).strftime("%Y-%m-%d")
                        run_start = run_start or auto_start
                        run_end = run_end or auto_end
                        logger.info(
                            f"[init_factor] {cls.factor_code} time_strategy=latest → "
                            f"matrix 公共区间 {run_start} ~ {run_end}"
                        )
                    elif time_strategy != "spec":
                        return {
                            "status": "failed",
                            "error": f"未知 time_strategy={time_strategy!r}; 支持 latest 或显式 start/end",
                        }
                logger.info(f"[init_factor] 跑 {cls.factor_code} ({cls.__name__}) — {run_start} ~ {run_end}")
                _emit_progress("init_factor:class_start",
                               f"跑 {cls.factor_code} ({run_start} ~ {run_end})",
                               payload={"class": cls.__name__, "factor_code": cls.factor_code,
                                        "start": str(run_start), "end": str(run_end)})
                cls_cache_dir = cache_dir if len(classes) == 1 else cache_dir / cls.factor_code
                cls_cache_dir.mkdir(parents=True, exist_ok=True)
                result = runner.run(
                    factor=cls,
                    start=run_start,
                    end=run_end,
                    save_cache=False,  # 自己落 cache 第三层, 不走 runner 内部 cache
                    data_loader=loader,  # ★ 注入 standard 模式 loader (识别 factor_code 跨依赖)
                    artifact=artifacts,
                    artifact_context={
                        "stage": "standard",
                        "cache_dir": str(cls_cache_dir),
                        "artifact_root": str(cls_cache_dir / "artifacts"),
                        "standard_path": str(standard_path),
                        "factor_py": str(factor_py),
                        "requested_factor_code": str(factor_code).upper(),
                        "factor_code": cls.factor_code,
                        "model_plan": model_plan or {},
                    },
                )
                if run_start:
                    run_starts.append(str(run_start))
                if run_end:
                    run_ends.append(str(run_end))
                self._write_cache_artifacts(result, cls_cache_dir, cls, entry, merge=merge)
                artifact_only = bool(result.metrics.get("artifact_only"))
                if run_backtest and not artifact_only:
                    backtest_results[cls.factor_code] = self._run_score_backtest_for_cache(
                        entry=entry,
                        factor_code=cls.factor_code,
                        cache_dir=cls_cache_dir,
                        spec=replace(backtest_spec_obj, force=True),
                    )
                elif run_backtest and artifact_only:
                    backtest_results[cls.factor_code] = {
                        "status": "skipped",
                        "reason": "artifact_only",
                    }
                _emit_progress("init_factor:class_done",
                               f"{cls.factor_code} 完成 (shape={list(result.factor_values.shape)})",
                               payload={"factor_code": cls.factor_code,
                                        "shape": list(result.factor_values.shape),
                                        "artifact_only": artifact_only})
                all_results[cls.factor_code] = {
                    "shape": list(result.factor_values.shape),
                    "coverage_mean": float(result.coverage_series.mean()) if len(result.coverage_series) else 0.0,
                    "target_universe": (
                        result.universe_context.pool
                        if result.universe_context is not None
                        else None
                    ),
                    "backtest": backtest_results.get(cls.factor_code),
                    "artifact": result.metrics.get("artifact"),
                    "artifact_only": artifact_only,
                }

        # 记录运行结果到 StateIndex (cache 边界 + lineage)
        self._write_cache_registry(
            cache_dir,
            entry,
            all_results,
            min(run_starts) if run_starts else start,
            max(run_ends) if run_ends else end,
            mode="update" if merge else "init",
        )
        _emit_progress("init_factor:cache_registry_written",
                       "StateIndex 运行记录写入完成", payload={"cache_dir": str(cache_dir)})
        return {
            "status": "done",
            "cache_dir": str(cache_dir),
            "factors": all_results,
            "backtest": backtest_results,
            "artifact_commands": {k: list(v) for k, v in artifact_commands.items()} if has_artifacts else {},
            "artifact_raw": list(artifact_raw) if has_artifacts else [],
        }

    def update_factor(
        self,
        factor_code: str,
        *,
        run_backtest: bool = False,
        backtest_spec: FactorBacktestSpec | dict | None = None,
        artifacts: str | list[str] | tuple[str, ...] | dict[str, Any] | None = None,
    ) -> dict:
        """增量更新单个因子 cache (取 cache 最新日期 → matrix 最新 enddate)."""
        backtest_spec_obj = self._coerce_backtest_spec(backtest_spec)
        from quant_core.factor import parse_factor_artifact_commands
        artifact_commands, _artifact_raw = parse_factor_artifact_commands(artifacts)
        has_artifacts = bool(artifact_commands)
        spec = self.plan_update(factor_code)
        if spec.mode == "skip" and has_artifacts:
            logger.info(f"[update_factor] {factor_code} cache 已最新, 但收到 artifact 指令, 执行手工调度 pass")
            result = self.init_factor(
                factor_code,
                merge=True,
                time_strategy="latest",
                run_backtest=run_backtest,
                backtest_spec=backtest_spec_obj,
                artifacts=artifacts,
            )
            result["run_spec"] = spec.__dict__
            return result
        if spec.mode == "skip":
            backtest_result = None
            if run_backtest:
                backtest_result = self.run_factor_backtest(
                    factor_code,
                    backtest_spec=backtest_spec_obj,
                    force=backtest_spec_obj.force,
                )
            return {
                "status": "skipped",
                "reason": spec.reason,
                "run_spec": spec.__dict__,
                "backtest": backtest_result,
            }
        if spec.mode in {"requires_training", "blocked"} and has_artifacts:
            logger.info(
                f"[update_factor] {factor_code} 计划状态为 {spec.mode}, "
                "但收到 artifact 指令, 交给 factor.py 手工调度"
            )
            result = self.init_factor(
                factor_code,
                start=spec.start or None,
                end=spec.end or None,
                force=spec.force,
                merge=spec.merge_cache,
                model_plan=spec.model_plan,
                run_backtest=run_backtest,
                backtest_spec=backtest_spec_obj,
                artifacts=artifacts,
            )
            result["run_spec"] = spec.__dict__
            return result
        if spec.mode in {"requires_training", "blocked"}:
            result = {
                "status": spec.mode,
                "reason": spec.reason,
                "run_spec": spec.__dict__,
                "model_plan": spec.model_plan,
            }
            if spec.model_plan:
                plan_path = self.write_model_update_plan(factor_code, spec.model_plan)
                result["model_plan_path"] = str(plan_path)
            return result
        if spec.mode == "init":
            logger.warning(f"[update_factor] {factor_code} 未初始化, 走 init_factor")
            return self.init_factor(
                factor_code,
                start=spec.start,
                end=spec.end,
                model_plan=spec.model_plan,
                run_backtest=run_backtest,
                backtest_spec=backtest_spec_obj,
                artifacts=artifacts,
            )
        if spec.mode != "update":
            return {"status": "failed", "error": spec.reason or f"无法规划 {factor_code} 增量"}

        logger.info(f"[update_factor] {factor_code} 增量 {spec.start} ~ {spec.end} ({spec.reason})")
        try:
            result = self.init_factor(
                factor_code,
                start=spec.start,
                end=spec.end,
                force=spec.force,
                merge=spec.merge_cache,
                model_plan=spec.model_plan,
                run_backtest=run_backtest,
                backtest_spec=backtest_spec_obj,
                artifacts=artifacts,
            )
        except ValueError as exc:
            # 计划区间内全为非交易日 (如跨周末/假日的窄增量) 属正常空窗, 不算失败
            if "没有可用交易日" in str(exc):
                return {
                    "status": "skipped",
                    "reason": f"区间无新交易日: {spec.start}~{spec.end}",
                    "run_spec": spec.__dict__,
                }
            raise
        # score 端点已前移, 失效轻量缓存避免同进程批量更新时下游读到旧水位
        self.invalidate_light_caches(factor_code)
        result["run_spec"] = spec.__dict__
        return result

    def seed_factor_from_score(
        self,
        factor_code: str,
        *,
        source_score: str | Path,
        source_score_scopes: dict[str, str | Path] | None = None,
        source_label: str = "",
        source_round: str = "",
        force: bool = False,
        update_after: bool = True,
        run_backtest: bool = False,
        backtest_spec: FactorBacktestSpec | dict | None = None,
    ) -> dict:
        """用已验收 research score 初始化标准 cache, 再按 pipeline 做增量追平.

        适用场景是 research/self_built 因子刚完成 backtest + align gate, 其
        ``rounds/rN/factors/<FACTOR_CODE>/score.parquet`` 已经是同一份公式的原始
        因子值。此时标准化不需要重跑完整历史, 只需要把验收 score 作为 cache 水位,
        再由 ``update_factor`` 从水位后一日补增量。
        """
        self.init_registry()
        entry = self._find_entry(factor_code)
        if entry is None:
            return {"status": "failed", "error": f"factor_code={factor_code!r} 不在 StateIndex"}
        withdrawn_reason = self._withdrawn_reason(entry)
        if withdrawn_reason:
            return {"status": "blocked", "error": withdrawn_reason}

        try:
            self.assert_no_cross_factor_cycle()
        except Exception as e:
            return {"status": "failed", "error": f"跨因子 DAG 环检测失败: {e}"}

        source_path = Path(source_score)
        if not source_path.exists():
            return {"status": "failed", "error": f"source_score 不存在: {source_path}"}

        cache_dir = self._cache_dir_for(entry)
        score_path = cache_dir / "score.parquet"
        if score_path.exists() and not force:
            return {
                "status": "skipped",
                "cache_dir": str(cache_dir),
                "reason": "cache exists",
            }

        try:
            score = pd.read_parquet(source_path)
        except Exception as exc:  # noqa: BLE001
            return {"status": "failed", "error": f"读取 source_score 失败: {type(exc).__name__}: {exc}"}
        if score.empty:
            return {"status": "failed", "error": f"source_score 为空: {source_path}"}
        if not isinstance(score.index, pd.DatetimeIndex):
            score = score.copy()
            score.index = pd.to_datetime(score.index, errors="coerce")
        score = score[~score.index.isna()].sort_index()
        if score.empty:
            return {"status": "failed", "error": f"source_score 无有效日期索引: {source_path}"}
        non_null_count = int(score.notna().sum().sum())
        if non_null_count <= 0:
            return {"status": "failed", "error": f"source_score 全部为空: {source_path}"}

        cache_dir.mkdir(parents=True, exist_ok=True)
        self._write_frame(score_path, score, merge=False)
        score_scope_summaries: dict[str, dict] = {}

        def summarize_scope(name: str, path: Path, frame: pd.DataFrame) -> None:
            first_i, last_i = self._index_time_bounds(frame.index) if len(frame) else (pd.NaT, pd.NaT)
            try:
                rel = str(path.relative_to(_PROJECT_ROOT))
            except ValueError:
                rel = str(path)
            score_scope_summaries[name] = {
                "shape": list(frame.shape),
                "first_date": None if pd.isna(first_i) else first_i.strftime("%Y-%m-%d"),
                "last_date": None if pd.isna(last_i) else last_i.strftime("%Y-%m-%d"),
                "non_null_count": int(frame.notna().sum().sum()),
                "source": rel,
            }

        if source_score_scopes:
            for scope_name, scope_source in sorted(source_score_scopes.items()):
                scope = str(scope_name).strip()
                if not scope:
                    return {"status": "failed", "error": "score scope name 不能为空"}
                scope_path = Path(scope_source)
                if not scope_path.exists():
                    return {"status": "failed", "error": f"score scope {scope!r} 不存在: {scope_path}"}
                if scope_path.resolve() == source_path.resolve():
                    scope_frame = score
                else:
                    try:
                        scope_frame = pd.read_parquet(scope_path)
                    except Exception as exc:  # noqa: BLE001
                        return {
                            "status": "failed",
                            "error": f"读取 score scope {scope!r} 失败: {type(exc).__name__}: {exc}",
                        }
                    if not isinstance(scope_frame.index, pd.DatetimeIndex):
                        scope_frame = scope_frame.copy()
                        scope_frame.index = pd.to_datetime(scope_frame.index, errors="coerce")
                    scope_frame = scope_frame[~scope_frame.index.isna()].sort_index()
                if scope_frame.empty:
                    return {"status": "failed", "error": f"score scope {scope!r} 为空: {scope_path}"}
                if int(scope_frame.notna().sum().sum()) <= 0:
                    return {"status": "failed", "error": f"score scope {scope!r} 全部为空: {scope_path}"}
                target_scope = cache_dir / f"score_{scope}.parquet"
                if scope == "market_industry_neutralized":
                    if target_scope.exists():
                        target_scope.unlink()
                    try:
                        os.link(score_path, target_scope)
                    except OSError:
                        self._write_frame(target_scope, scope_frame, merge=False)
                else:
                    self._write_frame(target_scope, scope_frame, merge=False)
                summarize_scope(scope, target_scope, scope_frame)
        start = pd.Timestamp(score.index[0]).strftime("%Y-%m-%d")
        end = pd.Timestamp(score.index[-1]).strftime("%Y-%m-%d")
        coverage = score.notna().mean(axis=1)
        if update_after:
            seed_policy = "research_score_seed_then_incremental_update"
        elif source_round:
            seed_policy = "research_score_seed_only"
        else:
            seed_policy = "external_score_seed_only"
        seed_summary = {
            "shape": list(score.shape),
            "coverage_mean": float(coverage.mean()) if len(coverage) else 0.0,
            "first_date": start,
            "last_date": end,
            "non_null_count": non_null_count,
            "target_universe": None,
            "seed_source": str(source_path),
            "score_scopes": score_scope_summaries,
        }
        (cache_dir / "meta.md").write_text(
            self._render_seed_meta_md(
                entry,
                factor_code=str(entry.get("factor_code") or factor_code).upper(),
                source_score=source_path,
                source_label=source_label,
                source_round=source_round,
                score=score,
                coverage_mean=seed_summary["coverage_mean"],
                seed_policy=seed_policy,
                update_after=update_after,
                score_scopes=score_scope_summaries,
            ),
            encoding="utf-8",
        )
        self._write_cache_registry(
            cache_dir,
            entry,
            {str(entry.get("factor_code") or factor_code).upper(): seed_summary},
            start,
            end,
            mode="seed",
        )

        backtest_spec_obj = replace(self._coerce_backtest_spec(backtest_spec), force=True)
        update_result = None
        if update_after:
            update_result = self.update_factor(
                factor_code,
                run_backtest=run_backtest,
                backtest_spec=backtest_spec_obj,
            )
        elif run_backtest:
            update_result = self.run_factor_backtest(
                factor_code,
                backtest_spec=backtest_spec_obj,
                force=True,
            )

        if update_result and update_result.get("status") in {"failed", "blocked", "requires_training"}:
            return {
                "status": "failed",
                "cache_dir": str(cache_dir),
                "seed": seed_summary,
                "update": update_result,
                "error": update_result.get("error") or update_result.get("reason") or update_result.get("status"),
            }

        return {
            "status": "done",
            "cache_dir": str(cache_dir),
            "seed": seed_summary,
            "update": update_result,
            "source_score": str(source_path),
            "score_scopes": score_scope_summaries,
            "seed_policy": seed_policy,
        }

    def repair_cache_registry(self, factor_code: str, *, force: bool = False) -> dict:
        """用已有 score.parquet 轻量补齐 StateIndex 运行记录, 不重算因子."""
        entry = self._find_entry(factor_code)
        if entry is None:
            return {"status": "failed", "error": f"factor_code={factor_code!r} 不在 registry"}
        cache_dir = self._cache_dir_for(entry)
        from quant_core.state_index import query as sq
        si_entity = sq.get_entity("factor_standard", factor_code.upper())
        if si_entity and si_entity.get("last_date") and not force:
            return {"status": "skipped", "reason": "StateIndex already has run data", "cache_dir": str(cache_dir)}
        summaries = self._summarize_existing_score_files(cache_dir)
        if not summaries:
            return {"status": "failed", "error": f"cache 中没有可修复的 score.parquet: {cache_dir}"}

        starts = [pd.Timestamp(s["first_date"]) for s in summaries.values() if s.get("first_date")]
        ends = [pd.Timestamp(s["last_date"]) for s in summaries.values() if s.get("last_date")]
        start = min(starts).strftime("%Y-%m-%d") if starts else None
        end = max(ends).strftime("%Y-%m-%d") if ends else None
        self._write_cache_registry(
            cache_dir,
            entry,
            summaries,
            start,
            end,
            mode="repair",
        )
        return {
            "status": "done",
            "cache_dir": str(cache_dir),
            "factors": summaries,
        }

    def watermark_report(self, factor_codes: list[str] | None = None) -> dict:
        """全池数据水位 + 连续性投影 (只读, 轻量).

        每因子: score cache 末日 vs dependency_end (轻量解析) vs 全市场最新交易日;
        近 60 个交易日窗口内做日期缺口检测 (仅对日频密度 score 生效)。
        分类: at_watermark / data_bounded / lagging / blocked / no_cache。
        """
        from quant_core.data.matrix import MatrixAdapter

        adapter = getattr(self, "_light_adapter", None)
        if adapter is None:
            adapter = MatrixAdapter()
            self._light_adapter = adapter
        calendar_matrix = "ricequant_cn_eq_stock_quote_1d_close"
        calendar_end = self._matrix_visibility_end(calendar_matrix)
        recent_calendar: list[pd.Timestamp] = []
        try:
            idx = adapter.load_frame(calendar_matrix, columns=[], warn_stale=False).index
            level = "ann_date" if "ann_date" in (idx.names or []) else (idx.names or [None])[0]
            cal = pd.to_datetime(idx.get_level_values(level)).unique().sort_values()
            recent_calendar = list(cal[-60:])
        except Exception:  # noqa: BLE001
            recent_calendar = []

        wanted = {c.upper() for c in factor_codes} if factor_codes else None
        rows: list[dict] = []
        for entry in self.list_factors():
            code = str(entry.get("factor_code") or "")
            if wanted and code.upper() not in wanted:
                continue
            if self._withdrawn_reason(entry):
                # 已退役因子 (如上游交付永久停更): 不参与水位/缺口报警, 仅计数
                rows.append(
                    {
                        "factor_code": code,
                        "status": "retired",
                        "score_end": None,
                        "dependency_end": None,
                        "blocked_reason": None,
                        "recent_gaps": [],
                    }
                )
                continue
            score_end = self._score_cache_end(code)
            # 外部 seed 因子 (incremental_ready=false / 无依赖声明): score 即水位事实源
            is_external_seed = entry.get("incremental_ready") is False or not (
                (entry.get("matrix_inputs") or []) or (entry.get("upstream_factor_codes") or [])
            )
            if is_external_seed:
                # seed 完整 ≠ 交付已消化: score_end 落后行情日历 > 容忍天数 → stale_seed,
                # 提示外部交付未拉取/未导入 (refresh 走 remote_factor.refresh_standard_seeds)。
                seed_status = "no_cache"
                lag_days: int | None = None
                if score_end is not None:
                    seed_status = "external_seed"
                    if calendar_end is not None and recent_calendar:
                        lag_days = int(sum(1 for d in recent_calendar if d > score_end))
                        if lag_days > 2:
                            seed_status = "stale_seed"
                rows.append(
                    {
                        "factor_code": code,
                        "status": seed_status,
                        "score_end": score_end.strftime("%Y-%m-%d") if score_end is not None else None,
                        "dependency_end": None,
                        "blocked_reason": (
                            f"外部 seed 落后行情日历 {lag_days} 交易日, 需刷新第三方交付"
                            if seed_status == "stale_seed"
                            else None
                        ),
                        "recent_gaps": [],
                    }
                )
                continue
            dep_end_str, dep_reason = self._dependency_end_light(entry)
            dep_end = pd.Timestamp(dep_end_str) if dep_end_str else None
            gaps: list[str] = []
            if score_end is not None and recent_calendar:
                try:
                    sidx = pd.read_parquet(
                        self._cache_dir_for(entry) / "score.parquet", columns=[]
                    ).index
                    lvl = "ann_date" if "ann_date" in (sidx.names or []) else (sidx.names or [None])[0]
                    sdates = set(pd.to_datetime(sidx.get_level_values(lvl)).unique())
                    window = [d for d in recent_calendar if d <= score_end]
                    # 仅日频密度 score 做缺口检测 (低频/月频因子不适用)
                    if window and len([d for d in window if d in sdates]) >= len(window) * 0.5:
                        covered = [d for d in window if d >= min(sdates)]
                        gaps = [
                            d.strftime("%Y-%m-%d") for d in covered if d not in sdates
                        ]
                except Exception:  # noqa: BLE001
                    gaps = []
            if score_end is None:
                status = "no_cache"
            elif dep_end is None:
                status = "blocked"
            elif score_end < dep_end:
                trading_lag = [d for d in recent_calendar if score_end < d <= dep_end]
                if recent_calendar and not trading_lag:
                    status = "data_bounded" if calendar_end is not None and dep_end < calendar_end else "at_watermark"
                else:
                    status = "lagging"
            elif calendar_end is not None and dep_end < calendar_end:
                status = "data_bounded"
            else:
                status = "at_watermark"
            rows.append(
                {
                    "factor_code": code,
                    "status": status,
                    "score_end": score_end.strftime("%Y-%m-%d") if score_end is not None else None,
                    "dependency_end": dep_end_str or None,
                    "blocked_reason": dep_reason or None,
                    "recent_gaps": gaps,
                }
            )
        summary: dict[str, int] = {}
        for row in rows:
            summary[row["status"]] = summary.get(row["status"], 0) + 1
        return {
            "calendar_end": calendar_end.strftime("%Y-%m-%d") if calendar_end is not None else None,
            "summary": summary,
            "gap_factors": [r["factor_code"] for r in rows if r["recent_gaps"]],
            "factors": rows,
        }

    def plan_all(self, factor_codes: list[str] | None = None) -> dict:
        """批量生成拓扑分层调度计划 (不执行计算)."""
        layers = self.dependency_layers(factor_codes)
        specs: dict[str, dict] = {}
        for layer in layers:
            for code in layer:
                try:
                    specs[code] = self.plan_update(code).__dict__
                except Exception as exc:  # noqa: BLE001
                    specs[code] = {
                        "factor_code": code,
                        "mode": "failed",
                        "start": "",
                        "end": "",
                        "reason": f"{type(exc).__name__}: {exc}",
                    }
        return {"layers": layers, "specs": specs}

    def update_all(
        self,
        factor_codes: list[str] | None = None,
        *,
        run_backtest: bool = False,
        backtest_spec: FactorBacktestSpec | dict | None = None,
        artifacts: str | list[str] | tuple[str, ...] | dict[str, Any] | None = None,
    ) -> dict:
        """按拓扑顺序批量增量更新 registry 中的因子."""
        results = {}
        blocked_or_failed: set[str] = set()
        entries = self._entry_by_code()
        backtest_spec_obj = self._coerce_backtest_spec(backtest_spec)
        for layer in self.dependency_layers(factor_codes):
            for code in layer:
                upstream_blockers = [
                    upstream
                    for upstream in (entries[code].get("upstream_factor_codes") or [])
                    if str(upstream).upper() in blocked_or_failed
                ]
                if upstream_blockers:
                    results[code] = {
                        "status": "skipped",
                        "reason": f"上游因子未成功更新: {sorted(set(upstream_blockers))}",
                    }
                    blocked_or_failed.add(code)
                    continue
                try:
                    spec = self.plan_update(code)
                    has_artifacts = bool(artifacts)
                    if spec.mode == "skip" and not has_artifacts:
                        results[code] = {
                            "status": "skipped",
                            "reason": spec.reason,
                            "run_spec": spec.__dict__,
                        }
                        continue
                    if spec.mode in {"requires_training", "blocked"} and not has_artifacts:
                        results[code] = {
                            "status": spec.mode,
                            "reason": spec.reason,
                            "run_spec": spec.__dict__,
                            "model_plan": spec.model_plan,
                        }
                        if spec.model_plan:
                            plan_path = self.write_model_update_plan(code, spec.model_plan)
                            results[code]["model_plan_path"] = str(plan_path)
                        blocked_or_failed.add(code)
                        continue
                    results[code] = self.update_factor(
                        code,
                        run_backtest=run_backtest,
                        backtest_spec=backtest_spec_obj,
                        artifacts=artifacts,
                    )
                    if results[code].get("status") in {"failed", "requires_training", "blocked"}:
                        blocked_or_failed.add(code)
                except Exception as e:
                    results[code] = {"status": "failed", "error": str(e)}
                    blocked_or_failed.add(code)
                    logger.error(f"[update_all] {code} 失败: {e}")
        return results

    # ----- 标准 score backtest / charts -----

    def run_factor_backtest(
        self,
        factor_code: str,
        *,
        backtest_spec: FactorBacktestSpec | dict | None = None,
        rebalance_period: int | None = None,
        groups: int | None = None,
        render_charts: bool | None = None,
        force: bool | None = None,
    ) -> dict:
        """对已落库的 standard factor score 运行标准回测与图表落库."""
        spec = self._coerce_backtest_spec(backtest_spec)
        if rebalance_period is not None:
            spec = replace(spec, rebalance_period=int(rebalance_period))
        if groups is not None:
            spec = replace(spec, n_groups=int(groups))
        if render_charts is not None:
            spec = replace(spec, render_charts=bool(render_charts))
        if force is not None:
            spec = replace(spec, force=bool(force))

        entry = self._find_entry(factor_code)
        if entry is None:
            self.init_registry()
            entry = self._find_entry(factor_code)
        if entry is None:
            return {"status": "failed", "error": f"factor_code={factor_code!r} 不在 StateIndex"}
        withdrawn_reason = self._withdrawn_reason(entry)
        if withdrawn_reason:
            return {"status": "blocked", "error": withdrawn_reason}

        cache_dir = self._cache_dir_for(entry)
        targets = self._score_cache_targets(cache_dir, fallback_code=str(entry.get("factor_code") or factor_code))
        if not targets:
            return {"status": "failed", "error": f"cache 中没有 score.parquet: {cache_dir}"}

        results = {}
        for code, cls_cache_dir in targets:
            results[code] = self._run_score_backtest_for_cache(
                entry=entry,
                factor_code=code,
                cache_dir=cls_cache_dir,
                spec=spec,
            )
        statuses = {str(item.get("status")) for item in results.values()}
        if statuses == {"skipped"}:
            status = "skipped"
        elif "failed" in statuses and len(statuses) == 1:
            status = "failed"
        elif "failed" in statuses:
            status = "partial"
        else:
            status = "done"
        return {
            "status": status,
            "cache_dir": str(cache_dir),
            "factors": results,
            "backtest_spec": self._backtest_spec_payload(spec),
        }

    @staticmethod
    def _score_cache_targets(cache_dir: Path, *, fallback_code: str) -> list[tuple[str, Path]]:
        score = cache_dir / "score.parquet"
        if score.exists():
            return [(str(fallback_code).upper(), cache_dir)]
        targets: list[tuple[str, Path]] = []
        if cache_dir.exists():
            for sub in sorted(cache_dir.iterdir()):
                if sub.is_dir() and (sub / "score.parquet").exists():
                    targets.append((sub.name.upper(), sub))
        return targets

    @staticmethod
    def _analysis_dir(cache_dir: Path, spec: FactorBacktestSpec) -> Path:
        name = str(spec.analysis_name or _DEFAULT_ANALYSIS_NAME).strip() or _DEFAULT_ANALYSIS_NAME
        # Keep the historical 20-group expanded layout at ``analysis/`` while
        # allowing 5/10/other group grids to coexist without overwriting it.
        if name == _DEFAULT_ANALYSIS_NAME and int(spec.n_groups) != 20:
            name = f"{name}_{int(spec.n_groups)}g"
        return cache_dir / name

    @staticmethod
    def _backtest_spec_payload(spec: FactorBacktestSpec) -> dict:
        return {item.name: getattr(spec, item.name) for item in fields(FactorBacktestSpec)}

    @staticmethod
    def _normalize_score_for_backtest(score: pd.DataFrame) -> pd.DataFrame:
        """Normalize in-memory score axes for matrix-backed analysis.

        Historical cache seeds may contain mixed date string formats and both
        Wind (000001.SZ) and RiceQuant (000001.XSHE) symbol styles.  The score
        cache itself remains untouched; the backtest view must be one row per
        date and one column per economic security.
        """
        out = score.copy()
        if not isinstance(out.index, pd.DatetimeIndex):
            out.index = pd.to_datetime(out.index, errors="coerce", format="mixed")
        else:
            out.index = pd.DatetimeIndex(out.index)
        out = out[~out.index.isna()].sort_index()
        if out.index.has_duplicates:
            out = out.groupby(level=0).mean()

        from quant_core.data.adapter.code_style import default_code_style, translate

        target_style = default_code_style()
        translated = [
            translate(col, target_style) if isinstance(col, str) else col
            for col in out.columns
        ]
        out.columns = translated
        if pd.Index(out.columns).has_duplicates:
            out = out.T.groupby(level=0).mean().T
        return out.sort_index(axis=1)

    def _score_backtest_params(
        self,
        entry: dict,
        spec: FactorBacktestSpec,
        *,
        universe_context,
        has_target_universe: bool,
    ):
        from quant_core.factor.backtest import (
            DEFAULT_RQ_ADJ_FACTOR_FIELD,
            DEFAULT_RQ_LISTED_DATE_FIELD,
            DEFAULT_RQ_ST_FIELD,
            DEFAULT_RQ_SUSPENDED_FIELD,
            DEFAULT_RQ_TRADEABLE_FIELD,
            FactorScoreBacktestParams,
            normalize_score_backtest_output_items,
        )

        price_fields = _runner_price_fields_for_entry(entry)
        close_field = spec.close_field or price_fields.get("close_field") or _DEFAULT_CLOSE_FIELD
        if spec.adj_factor_field == "":
            adj_factor_field = None
        elif spec.adj_factor_field is not None:
            adj_factor_field = spec.adj_factor_field
        else:
            adj_factor_field = price_fields.get("adj_factor_field") or DEFAULT_RQ_ADJ_FACTOR_FIELD

        return FactorScoreBacktestParams(
            rebalance_period=int(spec.rebalance_period),
            benchmark=spec.benchmark,
            benchmark_field=spec.benchmark_field,
            n_groups=int(spec.n_groups),
            universe=universe_context.pool if (universe_context is not None and has_target_universe) else None,
            entry_lag=int(spec.entry_lag),
            fuzzy_rebalance_start=bool(spec.fuzzy_rebalance_start),
            direction=spec.direction,
            winsorize_sigma=spec.winsorize_sigma,
            standardize=spec.standardize or "none",
            neutralize_industry=bool(spec.neutralize_industry),
            neutralize_size=bool(spec.neutralize_size),
            industry_scheme=spec.industry_scheme,
            industry_field=spec.industry_field,
            size_field=spec.size_field,
            min_listing_days=spec.min_listing_days,
            exclude_st=bool(spec.exclude_st),
            exclude_suspended=bool(spec.exclude_suspended),
            exclude_untradeable=bool(spec.exclude_untradeable),
            close_field=close_field,
            adj_factor_field=adj_factor_field,
            tradeable_field=spec.tradeable_field or DEFAULT_RQ_TRADEABLE_FIELD,
            st_field=spec.st_field or DEFAULT_RQ_ST_FIELD,
            suspended_field=spec.suspended_field or DEFAULT_RQ_SUSPENDED_FIELD,
            listed_date_field=spec.listed_date_field or DEFAULT_RQ_LISTED_DATE_FIELD,
            long_methods=_normalized_string_tuple(spec.long_methods, _DEFAULT_LONG_METHODS),
            label_windows=_normalized_string_tuple(spec.label_windows, _DEFAULT_LABEL_WINDOWS),
            barra_fields=_normalized_string_tuple(spec.barra_fields, ()),
            output_items=normalize_score_backtest_output_items(spec.output_items),
            require_universe_preprocess=True,
            write_processed_score=bool(spec.render_charts if spec.write_processed_score is None else spec.write_processed_score),
        )

    @staticmethod
    def _safe_path_component(value: str) -> str:
        text = str(value).strip().lower().replace(":", "_").replace(".", "_").replace("/", "_")
        return text or "unknown"

    def _resolve_backtest_pool(
        self,
        *,
        factor_code: str,
        pool: str,
        score: pd.DataFrame,
        inferred_context,
    ) -> tuple[str, Any | None, pd.DataFrame | None, str | None]:
        from quant_core.factor.runner import FactorUniverseContext, load_target_universe_frame, universe_matrix_name
        from quant_core.data.universe import normalize_index_order_book_id, ricequant_index_membership_matrix_name

        pool_key = str(pool).strip().lower()
        if pool_key == "auto":
            if inferred_context is None:
                return "all_market", None, None, None
            target = load_target_universe_frame(
                inferred_context,
                score.index,
                project_root=_PROJECT_ROOT,
                columns=list(score.columns),
            )
            return inferred_context.pool, inferred_context, target, None if target is not None else "auto universe matrix missing"
        if pool_key in {"all", "all_market", "wind_all_a"}:
            return "all_market", None, None, None

        fallback_matrix_name = universe_matrix_name(pool_key)
        try:
            rq_matrix_name = ricequant_index_membership_matrix_name(pool_key)
        except Exception:  # noqa: BLE001
            rq_matrix_name = None
        matrix_name = (
            rq_matrix_name
            if rq_matrix_name and _matrix_storage_exists(rq_matrix_name)
            else fallback_matrix_name
        )
        if matrix_name is None:
            return self._safe_path_component(pool_key), None, None, f"unknown pool {pool!r}"
        pool_id = normalize_index_order_book_id(pool_key)
        context = FactorUniverseContext(
            factor_code=str(factor_code).upper(),
            pool=pool_id,
            matrix_name=matrix_name,
            source_factor_codes=(str(factor_code).upper(),),
            inferred_from="factor_standard_backtest_grid",
        )
        target = load_target_universe_frame(
            context,
            score.index,
            project_root=_PROJECT_ROOT,
            columns=list(score.columns),
        )
        warning = None if target is not None else f"universe matrix missing: {matrix_name}"
        return self._safe_path_component(pool_id), context, target, warning

    def _spec_for_grid_cell(
        self,
        spec: FactorBacktestSpec,
        *,
        pool: str,
        mode: str,
        period: int,
    ) -> FactorBacktestSpec:
        benchmark_cfg = _POOL_BENCHMARKS.get(pool, {})
        if not benchmark_cfg:
            benchmark_cfg = _POOL_BENCHMARKS.get(str(pool).replace("_xshg", ".xshg").replace("_xshe", ".xshe"), {})
        benchmark = spec.benchmark
        benchmark_field = spec.benchmark_field
        if not benchmark_field and benchmark_cfg:
            benchmark = benchmark_cfg.get("benchmark") or benchmark
            benchmark_field = benchmark_cfg.get("benchmark_field")

        if mode == "market_neutralized":
            return replace(
                spec,
                rebalance_period=int(period),
                benchmark=benchmark,
                benchmark_field=benchmark_field,
                neutralize_industry=False,
                neutralize_size=True,
                size_field=spec.size_field or _DEFAULT_SIZE_FIELD,
            )
        if mode == "industry_neutralized":
            return replace(
                spec,
                rebalance_period=int(period),
                benchmark=benchmark,
                benchmark_field=benchmark_field,
                neutralize_industry=True,
                neutralize_size=False,
                industry_scheme=spec.industry_scheme or "sw",
            )
        if mode == "neutralized":
            return replace(
                spec,
                rebalance_period=int(period),
                benchmark=benchmark,
                benchmark_field=benchmark_field,
                neutralize_industry=True,
                neutralize_size=True,
                industry_scheme=spec.industry_scheme or "sw",
                size_field=spec.size_field or _DEFAULT_SIZE_FIELD,
            )
        return replace(
            spec,
            rebalance_period=int(period),
            benchmark=benchmark,
            benchmark_field=benchmark_field,
            neutralize_industry=False,
            neutralize_size=False,
        )

    def _dedupe_grid_outputs(
        self,
        *,
        out_dir: Path,
        pool_dir: Path,
        mode_dir: Path,
        output,
        force: bool,
    ) -> dict[str, str]:
        shared_targets = {
            "coverage.parquet": pool_dir / "coverage.parquet",
            "processed_score.parquet": mode_dir / "processed_score.parquet",
            "barra_correlation.parquet": mode_dir / "barra_correlation.parquet",
            "barra_regression.parquet": mode_dir / "barra_regression.parquet",
            "autocorrelation.parquet": mode_dir / "autocorrelation.parquet",
        }
        moved: dict[str, str] = {}
        for name, dst in shared_targets.items():
            src = out_dir / name
            if not src.exists():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                if force:
                    dst.unlink()
                    src.replace(dst)
                else:
                    src.unlink()
            else:
                src.replace(dst)
            output.paths[name] = str(dst)
            moved[name] = str(dst)
        return moved

    @staticmethod
    def _shared_backtest_output_paths(pool_dir: Path, mode_dir: Path) -> dict[str, Path]:
        return {
            "coverage.parquet": pool_dir / "coverage.parquet",
            "processed_score.parquet": mode_dir / "processed_score.parquet",
            "barra_correlation.parquet": mode_dir / "barra_correlation.parquet",
            "barra_regression.parquet": mode_dir / "barra_regression.parquet",
            "autocorrelation.parquet": mode_dir / "autocorrelation.parquet",
        }

    @classmethod
    def _requested_backtest_output_paths(
        cls,
        *,
        out_dir: Path,
        pool_dir: Path,
        mode_dir: Path,
        params,
    ) -> tuple[Path, ...]:
        from quant_core.factor.backtest import score_backtest_standard_output_files

        shared = cls._shared_backtest_output_paths(pool_dir, mode_dir)
        files = score_backtest_standard_output_files(
            params.output_items,
            write_processed_score=bool(params.write_processed_score),
        )
        return tuple(shared.get(name, out_dir / name) for name in files)

    @classmethod
    def _requested_backtest_outputs_exist(
        cls,
        *,
        out_dir: Path,
        pool_dir: Path,
        mode_dir: Path,
        params,
    ) -> bool:
        paths = cls._requested_backtest_output_paths(
            out_dir=out_dir,
            pool_dir=pool_dir,
            mode_dir=mode_dir,
            params=params,
        )
        return bool(paths) and all(cls._requested_backtest_output_exists(path) for path in paths)

    @staticmethod
    def _requested_backtest_output_exists(path: Path) -> bool:
        if not path.exists():
            return False
        if path.name not in {"barra_correlation.parquet", "barra_regression.parquet"}:
            return True
        try:
            import pyarrow.parquet as pq

            return int(pq.ParquetFile(path).metadata.num_columns) > 0
        except Exception:  # noqa: BLE001
            try:
                return len(pd.read_parquet(path).columns) > 0
            except Exception:  # noqa: BLE001
                return False

    @classmethod
    def _remove_requested_backtest_outputs(
        cls,
        *,
        out_dir: Path,
        pool_dir: Path,
        mode_dir: Path,
        params,
    ) -> None:
        for path in cls._requested_backtest_output_paths(
            out_dir=out_dir,
            pool_dir=pool_dir,
            mode_dir=mode_dir,
            params=params,
        ):
            if path.exists():
                path.unlink()

    @staticmethod
    def _backtest_cell_matches(out_dir: Path, params) -> bool:
        params_path = out_dir / "params.json"
        if not params_path.exists():
            return False
        try:
            existing = json.loads(params_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return False
        current = params.to_dict()
        keys = (
            "rebalance_period",
            "benchmark",
            "benchmark_field",
            "n_groups",
            "universe",
            "entry_lag",
            "fuzzy_rebalance_start",
            "direction",
            "winsorize_sigma",
            "standardize",
            "neutralize_industry",
            "neutralize_size",
            "industry_scheme",
            "industry_field",
            "size_field",
            "min_listing_days",
            "exclude_st",
            "exclude_suspended",
            "exclude_untradeable",
            "close_field",
            "adj_factor_field",
            "tradeable_field",
            "st_field",
            "suspended_field",
            "listed_date_field",
            "long_methods",
            "label_windows",
            "barra_fields",
            "write_processed_score",
        )
        for key in keys:
            if existing.get(key) != current.get(key):
                return False
        return True

    def _run_score_backtest_for_cache(
        self,
        *,
        entry: dict,
        factor_code: str,
        cache_dir: Path,
        spec: FactorBacktestSpec,
    ) -> dict:
        score_path = cache_dir / "score.parquet"
        if not score_path.exists():
            return {"status": "failed", "error": f"score.parquet 不存在: {score_path}"}
        analysis_root = self._analysis_dir(cache_dir, spec)

        score = pd.read_parquet(score_path)
        if score.empty:
            return {"status": "failed", "error": f"score.parquet 为空: {score_path}"}
        score = self._normalize_score_for_backtest(score)
        if score.empty:
            return {"status": "failed", "error": f"score.parquet 无有效日期索引: {score_path}"}

        from quant_core.factor.backtest import (
            _listed_days_from_dates,
            _load_close_frame,
            _load_matrix_field,
            _normalize_benchmark_frame,
            _resolve_industry_field,
            normalize_score_backtest_output_items,
            run_score_backtest,
            score_backtest_outputs_require_price,
        )
        from quant_core.factor.runner import infer_standard_factor_universe

        _emit_progress(
            "factor_backtest:start",
            f"{factor_code}: 运行 score backtest",
            payload={
                "factor_code": factor_code,
                "cache_dir": str(cache_dir),
                "periods": list(_normalized_periods(spec)),
                "groups": int(spec.n_groups),
            },
        )
        inferred_context = infer_standard_factor_universe(factor_code, project_root=_PROJECT_ROOT)
        results: dict[str, Any] = {}
        periods = _normalized_periods(spec)
        modes = _normalized_modes(spec)
        pools = _normalized_pools(spec)
        selected_output_items = set(normalize_score_backtest_output_items(spec.output_items))
        period_grid = (
            (max(periods),)
            if selected_output_items and selected_output_items <= _SHARED_BACKTEST_OUTPUT_ITEMS
            else periods
        )
        needs_price = score_backtest_outputs_require_price(spec.output_items)
        data_spec = replace(spec, rebalance_period=max(period_grid))
        data_params = self._score_backtest_params(
            entry,
            data_spec,
            universe_context=None,
            has_target_universe=False,
        )
        try:
            close_cache = None
            if needs_price:
                close_cache = _load_close_frame(
                    data_params,
                    score,
                    close=None,
                    data_loader=None,
                )
            tradeable_cache = None
            if data_params.exclude_untradeable and data_params.tradeable_field:
                tradeable_cache = _load_matrix_field(
                    data_params.tradeable_field,
                    score,
                    data_params,
                    data_loader=None,
                    name="tradeable",
                    columns=score.columns,
                )
            st_cache = None
            if data_params.exclude_st and data_params.st_field:
                st_cache = _load_matrix_field(
                    data_params.st_field,
                    score,
                    data_params,
                    data_loader=None,
                    name="st",
                    columns=score.columns,
                )
            suspended_cache = None
            if data_params.exclude_suspended and data_params.suspended_field:
                suspended_cache = _load_matrix_field(
                    data_params.suspended_field,
                    score,
                    data_params,
                    data_loader=None,
                    name="suspended",
                    columns=score.columns,
                )
            listed_days_cache = None
            if data_params.min_listing_days is not None and data_params.listed_date_field:
                listed_date = _load_matrix_field(
                    data_params.listed_date_field,
                    score,
                    data_params,
                    data_loader=None,
                    name="listed_date",
                    columns=score.columns,
                )
                listed_calendar = close_cache.index if close_cache is not None else score.index
                listed_days_cache = _listed_days_from_dates(
                    listed_date,
                    listed_calendar,
                    score.columns,
                )
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "failed",
                "error": f"preload backtest data failed: {type(exc).__name__}: {exc}",
                "output_dir": str(analysis_root),
            }

        benchmark_cache: dict[tuple[str | None, str | None, int], Any] = {}
        industry_cache: dict[str, Any] = {}
        size_cache: dict[str, Any] = {}
        barra_cache: dict[str, Any] = {}

        for requested_pool in pools:
            pool_name, universe_context, target_universe, pool_warning = self._resolve_backtest_pool(
                factor_code=factor_code,
                pool=requested_pool,
                score=score,
                inferred_context=inferred_context,
            )
            pool_dir = analysis_root / self._safe_path_component(pool_name)
            pool_dir.mkdir(parents=True, exist_ok=True)
            if pool_warning and pool_name != "all_market":
                results[pool_name] = {
                    "status": "skipped",
                    "reason": pool_warning,
                    "pool_dir": str(pool_dir),
                }
                continue
            results.setdefault(pool_name, {"status": "done", "pool_dir": str(pool_dir), "modes": {}})
            for mode in modes:
                mode_dir = pool_dir / mode
                mode_dir.mkdir(parents=True, exist_ok=True)
                mode_results = {}
                processed_score_cache = None
                for period in period_grid:
                    cell_spec = self._spec_for_grid_cell(spec, pool=pool_name, mode=mode, period=int(period))
                    out_dir = mode_dir / f"rebalance_{int(period)}d"
                    summary_path = out_dir / "summary.parquet"
                    params = self._score_backtest_params(
                        entry,
                        cell_spec,
                        universe_context=universe_context,
                        has_target_universe=target_universe is not None,
                    )
                    requested_outputs_exist = self._requested_backtest_outputs_exist(
                        out_dir=out_dir,
                        pool_dir=pool_dir,
                        mode_dir=mode_dir,
                        params=params,
                    )
                    params_match = self._backtest_cell_matches(out_dir, params)
                    if not spec.force and requested_outputs_exist:
                        mode_results[f"{int(period)}d"] = {
                            "status": "skipped",
                            "reason": "backtest exists",
                            "output_dir": str(out_dir),
                        }
                        continue
                    if out_dir.exists() and spec.force:
                        self._remove_requested_backtest_outputs(
                            out_dir=out_dir,
                            pool_dir=pool_dir,
                            mode_dir=mode_dir,
                            params=params,
                        )
                    elif out_dir.exists() and summary_path.exists() and "summary" in selected_output_items:
                        self._remove_requested_backtest_outputs(
                            out_dir=out_dir,
                            pool_dir=pool_dir,
                            mode_dir=mode_dir,
                            params=params,
                        )
                    benchmark_key = (params.benchmark_field, params.benchmark, int(params.rebalance_period or 0))
                    if needs_price and benchmark_key not in benchmark_cache:
                        benchmark_cache[benchmark_key] = _normalize_benchmark_frame(
                            params,
                            None,
                            score=score,
                            data_loader=None,
                        )
                    elif not needs_price:
                        benchmark_cache.setdefault(benchmark_key, None)
                    industry_cache_key = _resolve_industry_field(params) or ""
                    industry_frame = None
                    if params.neutralize_industry and industry_cache_key:
                        if industry_cache_key not in industry_cache:
                            industry_cache[industry_cache_key] = _load_matrix_field(
                                industry_cache_key,
                                score,
                                params,
                                data_loader=None,
                                name="industry",
                                columns=score.columns,
                                before_days=370,
                            )
                        industry_frame = industry_cache[industry_cache_key]
                    size_frame = None
                    if params.neutralize_size and params.size_field:
                        if params.size_field not in size_cache:
                            size_cache[params.size_field] = _load_matrix_field(
                                params.size_field,
                                score,
                                params,
                                data_loader=None,
                                name="size",
                                columns=score.columns,
                            )
                        size_frame = size_cache[params.size_field]
                    barra_factors = None
                    if params.barra_fields and selected_output_items & {"barra_correlation", "barra_regression", "period_labels"}:
                        barra_factors = {}
                        for field in _normalized_string_tuple(params.barra_fields, ()):
                            if field not in barra_cache:
                                barra_cache[field] = _load_matrix_field(
                                    field,
                                    score,
                                    params,
                                    data_loader=None,
                                    name=f"barra_{field}",
                                    columns=score.columns,
                                    before_days=370,
                                )
                            barra_factors[field] = barra_cache[field]
                    try:
                        output = run_score_backtest(
                            score,
                            out_dir,
                            params,
                            preprocessed_score=processed_score_cache,
                            close=close_cache,
                            benchmark_close=benchmark_cache[benchmark_key],
                            target_universe=target_universe,
                            tradeable=tradeable_cache,
                            st=st_cache,
                            suspended=suspended_cache,
                            listed_days=listed_days_cache,
                            industry=industry_frame,
                            size=size_frame,
                            barra_factors=barra_factors,
                            write_legacy=bool(spec.write_legacy),
                            write_charts=False,
                        )
                        if processed_score_cache is None:
                            processed_score_cache = output.processed_score
                    except Exception as exc:  # noqa: BLE001
                        mode_results[f"{int(period)}d"] = {
                            "status": "failed",
                            "error": f"{type(exc).__name__}: {exc}",
                            "output_dir": str(out_dir),
                        }
                        continue
                    chart_paths = {}
                    if spec.render_charts and "charts" in selected_output_items:
                        from quant_core.factor.charts import render_score_backtest_charts

                        chart_paths = {
                            key: str(path)
                            for key, path in render_score_backtest_charts(out_dir).items()
                        }
                    shared_outputs = self._dedupe_grid_outputs(
                        out_dir=out_dir,
                        pool_dir=pool_dir,
                        mode_dir=mode_dir,
                        output=output,
                        force=bool(spec.force or not params_match),
                    )
                    summary = self._write_backtest_summary_json(
                        factor_code=factor_code,
                        cache_dir=cache_dir,
                        out_dir=out_dir,
                        output=output,
                        chart_paths=chart_paths,
                        universe_context=universe_context,
                        target_universe_loaded=target_universe is not None,
                        pool=pool_name,
                        preprocess_mode=mode,
                        shared_outputs=shared_outputs,
                    ) if "summary" in selected_output_items else None
                    mode_results[f"{int(period)}d"] = {
                        "status": "done",
                        "output_dir": str(out_dir),
                        "params": output.params.to_dict(),
                        "summary": summary,
                        "charts": chart_paths,
                        "warnings": output.warnings,
                        "shared_outputs": shared_outputs,
                    }
                results[pool_name]["modes"][mode] = mode_results

        flat_statuses = []
        for pool_payload in results.values():
            if not isinstance(pool_payload, dict):
                continue
            if pool_payload.get("status") == "skipped":
                flat_statuses.append("skipped")
            for mode_payload in (pool_payload.get("modes") or {}).values():
                for period_payload in mode_payload.values():
                    flat_statuses.append(str(period_payload.get("status")))
        if flat_statuses and all(s == "skipped" for s in flat_statuses):
            status = "skipped"
        elif any(s == "failed" for s in flat_statuses):
            status = "partial" if any(s == "done" for s in flat_statuses) else "failed"
        else:
            status = "done"

        _emit_progress(
            "factor_backtest:done",
            f"{factor_code}: score backtest 完成",
            payload={"factor_code": factor_code, "output_dir": str(analysis_root)},
        )
        return {
            "status": status,
            "output_dir": str(analysis_root),
            "results": results,
        }

    def _write_backtest_summary_json(
        self,
        *,
        factor_code: str,
        cache_dir: Path,
        out_dir: Path,
        output,
        chart_paths: dict[str, str],
        universe_context,
        target_universe_loaded: bool,
        pool: str | None = None,
        preprocess_mode: str | None = None,
        shared_outputs: dict[str, str] | None = None,
    ) -> dict:
        summary_row = output.summary.iloc[0].to_dict() if not output.summary.empty else {}
        payload = {
            "factor_code": str(factor_code).upper(),
            "rebalance_period": int(output.params.main_rebalance_period()),
            "groups": int(output.params.n_groups),
            "analysis_name": out_dir.parents[2].name if len(out_dir.parents) >= 3 else None,
            "pool": pool,
            "preprocess_mode": preprocess_mode,
            "cache_dir": self._rel_path(cache_dir),
            "output_dir": self._rel_path(out_dir),
            "date_range": self._frame_date_range(output.long_nav),
            "target_universe": universe_context.pool if universe_context is not None else None,
            "target_universe_matrix": universe_context.matrix_name if universe_context is not None else None,
            "target_universe_loaded": bool(target_universe_loaded),
            "params": output.params.to_dict(),
            "metrics": {key: _safe_json(value) for key, value in summary_row.items()},
            "warnings": output.warnings,
            "charts": {key: self._rel_path(Path(path)) for key, path in chart_paths.items()},
            "shared_outputs": {
                name: self._rel_path(Path(path))
                for name, path in (shared_outputs or {}).items()
            },
            "standard_outputs": {
                name: self._rel_path(Path(path))
                for name, path in output.paths.items()
            },
        }
        (out_dir / "summary.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=_safe_json),
            encoding="utf-8",
        )
        return payload

    @staticmethod
    def _frame_date_range(frame: pd.DataFrame) -> dict[str, str | None]:
        if frame is None or frame.empty:
            return {"start": None, "end": None}
        idx = pd.to_datetime(frame.index, errors="coerce")
        idx = idx[~pd.isna(idx)]
        if len(idx) == 0:
            return {"start": None, "end": None}
        return {
            "start": pd.Timestamp(idx.min()).date().isoformat(),
            "end": pd.Timestamp(idx.max()).date().isoformat(),
        }

    @staticmethod
    def _rel_path(path: Path) -> str:
        try:
            return str(path.relative_to(_PROJECT_ROOT))
        except ValueError:
            return str(path)

    def detect_orphan_caches(self) -> list[Path]:
        """扫 .data/cache/ 找未注册的孤儿 cache 目录.

        Returns: 孤儿 cache 目录列表 (用户应手动 rm -rf 或 standardize 注册).
        """
        registered_paths: set[str] = set()
        for entry in self.list_factors():
            try:
                registered_paths.add(str(self._cache_dir_for(entry).relative_to(self.cache_root)))
            except ValueError:
                continue

        orphans = []
        # 扫一级 (老 panyue_factor_xxx 模式) + 二级 (新 style/name 模式)
        for top in self.cache_root.iterdir():
            if not top.is_dir() or top.name.startswith("_") or top.name.startswith("."):
                continue
            if top.name == "research":
                continue  # research/ 是探索期临时结果保留字, 不算孤儿
            # 一级路径 e.g. panyue_factor_xxx → 检查是否在 registered_paths
            if top.name in registered_paths:
                continue
            # 二级 — top 是 style 目录, 看子目录
            has_factor_subdir = False
            for sub in top.iterdir():
                if not sub.is_dir():
                    continue
                rel = f"{top.name}/{sub.name}"
                if rel in registered_paths:
                    has_factor_subdir = True
                    continue
                # 二级孤儿
                if (sub / "score.parquet").exists() or any(p.is_dir() for p in sub.iterdir()):
                    orphans.append(sub)
            if not has_factor_subdir and any((top / f).exists() for f in ("score.parquet", "meta.md", "meta.json")):
                # 一级孤儿 (老格式 e.g. panyue_factor_xxx 直接含 score.parquet)
                orphans.append(top)
        return orphans

    def status(self, factor_code: str | None = None, *, check_orphans: bool = True) -> dict:
        """看 cache 状态: 最新日期 / 行数 / 大小.

        Args:
            factor_code: 指定单个因子, 默认全部
            check_orphans: 是否扫孤儿 cache (默认 True)
        """
        if factor_code:
            codes = [factor_code]
        else:
            codes = [e["factor_code"] for e in self.list_factors()]

        out = {}
        if check_orphans and not factor_code:
            orphans = self.detect_orphan_caches()
            if orphans:
                out["_orphan_caches"] = [str(p.relative_to(self.cache_root.parent)) for p in orphans]
        for code in codes:
            entry = self._find_entry(code)
            if entry is None:
                out[code] = {"status": "not_registered"}
                continue
            cache_dir = self._cache_dir_for(entry)
            if not cache_dir.exists():
                out[code] = {"status": "not_initialized"}
                continue
            # 优先看顶层 score.parquet (单 Factor), 否则看子目录 (多 Factor)
            score = cache_dir / "score.parquet"
            if not score.exists():
                # 多因子模式 — 列子目录
                subs = [p for p in cache_dir.iterdir() if p.is_dir()]
                if not subs:
                    out[code] = {"status": "partial", "cache_dir": str(cache_dir)}
                    continue
                sub_status = {}
                for sub in subs:
                    sub_score = sub / "score.parquet"
                    if sub_score.exists():
                        df = pd.read_parquet(sub_score)
                        sub_status[sub.name] = {
                            "rows": len(df), "cols": df.shape[1],
                            "first_date": str(df.index[0]) if len(df) else None,
                            "last_date": str(df.index[-1]) if len(df) else None,
                            "size_mb": round(sub_score.stat().st_size / 1024 / 1024, 2),
                        }
                out[code] = {"status": "initialized_multi", "factors": sub_status, "cache_dir": str(cache_dir)}
            else:
                df = pd.read_parquet(score)
                out[code] = {
                    "status": "initialized",
                    "cache_dir": str(cache_dir),
                    "rows": len(df), "cols": df.shape[1],
                    "first_date": str(df.index[0]) if len(df) else None,
                    "last_date": str(df.index[-1]) if len(df) else None,
                    "size_mb": round(score.stat().st_size / 1024 / 1024, 2),
                }
        return out

    def _summarize_existing_score_files(self, cache_dir: Path) -> dict:
        summaries: dict[str, dict] = {}

        def summarize(name: str, score_path: Path) -> None:
            df = pd.read_parquet(score_path)
            first, last = self._index_time_bounds(df.index) if len(df) else (pd.NaT, pd.NaT)
            try:
                source = str(score_path.relative_to(_PROJECT_ROOT))
            except ValueError:
                source = str(score_path)
            summaries[name] = {
                "shape": list(df.shape),
                "first_date": None if pd.isna(first) else first.strftime("%Y-%m-%d"),
                "last_date": None if pd.isna(last) else last.strftime("%Y-%m-%d"),
                "source": source,
            }

        score = cache_dir / "score.parquet"
        if score.exists():
            summarize(cache_dir.name.upper(), score)
            return summaries
        if cache_dir.exists():
            for sub in sorted(cache_dir.iterdir()):
                sub_score = sub / "score.parquet" if sub.is_dir() else None
                if sub_score and sub_score.exists():
                    summarize(sub.name, sub_score)
        return summaries

    def factor_state(self, factor_code: str, _seen: set[str] | None = None) -> dict:
        """生成 agent/Web 可消费的标准因子状态投影."""
        seen = set(_seen or set())
        if factor_code in seen:
            return {
                "factor_code": factor_code,
                "lifecycle": "standard",
                "cache_status": "cycle_guard",
                "next_action": "inspect",
            }
        seen.add(factor_code)
        entry = self._find_entry(factor_code)
        if entry is None:
            return {"factor_code": factor_code, "lifecycle": "unknown", "cache_status": "not_registered"}

        status = self.status(factor_code, check_orphans=False).get(factor_code, {})
        try:
            spec = self.plan_update(factor_code)
        except Exception as exc:  # noqa: BLE001
            spec = FactorRunSpec(factor_code, "unknown", "", "", reason=f"{type(exc).__name__}: {exc}")
        upstream_codes = [str(c).upper() for c in (entry.get("upstream_factor_codes") or [])]
        upstream_blockers = []
        for upstream_code in upstream_codes:
            upstream_state = self.factor_state(upstream_code, _seen=seen)
            upstream_action = upstream_state.get("next_action")
            upstream_stale = bool((upstream_state.get("watermark") or {}).get("stale"))
            upstream_cache_status = (upstream_state.get("cache") or {}).get("status")
            if upstream_stale or upstream_action in {"init", "update", "inspect"} or upstream_cache_status in {"not_initialized", "partial"}:
                upstream_blockers.append({
                    "factor_code": upstream_code,
                    "next_action": upstream_action,
                    "cache_status": upstream_cache_status,
                    "reason": (upstream_state.get("watermark") or {}).get("reason"),
                })

        last_date = status.get("last_date")
        own_stale = spec.mode in {"init", "update", "requires_training", "blocked"}
        stale = own_stale or bool(upstream_blockers)
        if status.get("status") in {"not_initialized", "partial"}:
            next_action = "init"
        elif spec.mode == "requires_training":
            next_action = "train_model"
        elif spec.mode == "blocked":
            next_action = "inspect_model"
        elif spec.mode == "init":
            next_action = "init"
        elif upstream_blockers:
            next_action = "update_upstream"
        elif own_stale:
            next_action = "update"
        elif spec.mode == "skip":
            next_action = "none"
        else:
            next_action = "inspect"
        return {
            "factor_code": factor_code,
            "lifecycle": "standard",
            "standard_path": entry.get("standard_path"),
            "style": entry.get("style"),
            "category": entry.get("category"),
            "origin": entry.get("origin"),
            "dependencies": {
                "matrix_inputs": entry.get("matrix_inputs") or [],
                "upstream_factor_codes": upstream_codes,
                "cache_inputs": entry.get("cache_inputs") or [],
            },
            "cache": status,
            "watermark": {
                "cache_last_date": last_date,
                "planned_start": spec.start,
                "dependency_end_date": spec.end,
                "matrix_end_date": spec.end,
                "stale": stale,
                "self_stale": own_stale,
                "upstream_blockers": upstream_blockers,
                "reason": spec.reason,
            },
            "model_update": spec.model_plan,
            "next_action": next_action,
        }

    def states(self, factor_code: str | None = None) -> dict:
        """生成单个或全部标准因子状态投影."""
        if factor_code:
            return {factor_code: self.factor_state(factor_code)}
        return {
            entry["factor_code"]: self.factor_state(entry["factor_code"])
            for entry in self.list_factors()
            if entry.get("factor_code")
        }

    def state_summary(self) -> dict:
        """按 next_action 聚合标准因子状态, 供 Web/agent 快速看板使用."""
        states = self.states()
        by_action: dict[str, list[str]] = {}
        stale_count = 0
        for code, state in states.items():
            action = str(state.get("next_action") or "unknown")
            by_action.setdefault(action, []).append(code)
            if (state.get("watermark") or {}).get("stale"):
                stale_count += 1
        return {
            "total": len(states),
            "stale": stale_count,
            "by_next_action": {k: sorted(v) for k, v in sorted(by_action.items())},
        }

    # ----- 内部: 写 cache 产物 -----

    def _write_cache_artifacts(self, result, cache_dir: Path, cls, entry: dict, *, merge: bool = False) -> None:
        """落单个 Factor 类的 cache 产物到 cache_dir.

        产物:
            - score.parquet (factor_values)
            - artifact_result.json (可选手工调度结果)
            - meta.md (lineage)
        """
        cache_dir.mkdir(parents=True, exist_ok=True)
        artifact_payload = result.metrics.get("artifact")
        if artifact_payload:
            (cache_dir / "artifact_result.json").write_text(
                json.dumps(artifact_payload, ensure_ascii=False, indent=2, default=_safe_json),
                encoding="utf-8",
            )
        artifact_only = bool(result.metrics.get("artifact_only"))
        # score.parquet — ★ standard 池只落 raw score (factor calc 原始输出, 2026-06-10 原则):
        # FactorRunner.factor_values 是 postprocess final 版本, 入池会与池侧 raw 口径断层
        # (实测 AMOUNT_1M raw 元 vs zscore 边界相关掉到 0.20), postprocess 属消费端派生物。
        if not artifact_only:
            post_results = getattr(result, "post_processing_results", None) or {}
            raw_frame = post_results.get("raw")
            if isinstance(raw_frame, pd.DataFrame) and not raw_frame.empty:
                membership = result.factor_values.attrs.get("symbol_membership")
                if isinstance(membership, pd.DataFrame):
                    aligned = (
                        membership.reindex(index=raw_frame.index, columns=raw_frame.columns)
                        .fillna(False)
                        .astype(bool)
                    )
                    raw_frame = raw_frame.where(aligned)
                score_frame = raw_frame
            else:
                score_frame = result.factor_values
            self._write_frame(cache_dir / "score.parquet", score_frame, merge=merge)

        # meta.md (lineage)
        meta = self._render_meta_md(cls, entry, result)
        (cache_dir / "meta.md").write_text(meta, encoding="utf-8")

    @staticmethod
    def _write_frame(path: Path, frame: pd.DataFrame, *, merge: bool = False) -> None:
        """写 parquet; merge=True 时与旧数据按 index 去重合并."""
        def normalize_score_frame(df: pd.DataFrame) -> pd.DataFrame:
            out = df.copy()
            out.index = pd.to_datetime(out.index, errors="coerce", format="mixed")
            out = out[~out.index.isna()]
            out.index = pd.DatetimeIndex(out.index, name=out.index.name or "date")

            from quant_core.data.adapter.code_style import default_code_style, translate

            target_style = default_code_style()
            out.columns = [
                translate(col, target_style) if isinstance(col, str) else col
                for col in out.columns
            ]
            if pd.Index(out.columns).has_duplicates:
                out = out.T.groupby(level=0).mean().T
            return out

        out = normalize_score_frame(frame)
        if merge and path.exists():
            old = normalize_score_frame(pd.read_parquet(path))
            out = pd.concat([old, out])
            out = out[~out.index.duplicated(keep="last")]
            try:
                out = out.sort_index()
            except Exception:
                pass
        out.index.name = out.index.name or "date"
        out.to_parquet(path)

    @staticmethod
    def _anchor_lines(source_path: str) -> str:
        """result meta 的 code 锚定行: code_path + code_version + quant_core_ver."""
        from quant_core import __version__ as quant_core_ver
        sp = str(source_path or "")
        version = sp.rstrip("/").rsplit("/", 1)[-1] if sp else "v?"
        return (
            f"- code_path: {sp}\n"
            f"- code_version: {version}\n"
            f"- quant_core_ver: {quant_core_ver}"
        )

    def _render_meta_md(self, cls, entry: dict, result) -> str:
        deps = ", ".join(d.field for d in cls.dependencies)
        return f"""# {cls.factor_code} cache meta

## Lineage

- factor_code: {cls.factor_code}
- factor_name: {cls.factor_name}
{self._anchor_lines(entry.get("standard_path"))}
- user: {entry.get("user")}
- origin: {entry.get("origin")}
- category: {entry.get("category")}

## Dependencies

{deps}

## Run info

- run_id: {result.run_id}
- shape: {result.factor_values.shape}
- first_date: {result.factor_values.index[0] if len(result.factor_values) else "N/A"}
- last_date: {result.factor_values.index[-1] if len(result.factor_values) else "N/A"}
- coverage_mean: {float(result.coverage_series.mean()) if len(result.coverage_series) else 0.0:.4f}
- target_universe: {result.universe_context.pool if result.universe_context else "N/A"}
- target_universe_matrix: {result.universe_context.matrix_name if result.universe_context else "N/A"}
- duration_ms: {result.duration_ms}
- artifact_only: {bool(result.metrics.get("artifact_only"))}

## 增量边界

cache 第三层由 `data/pipeline/sources/factor_standard/pipeline.py` 维护.
增量更新走 `pipeline.update_factor({cls.factor_code!r})`.
"""

    def _render_seed_meta_md(
        self,
        entry: dict,
        *,
        factor_code: str,
        source_score: Path,
        source_label: str,
        source_round: str,
        score: pd.DataFrame,
        coverage_mean: float,
        seed_policy: str = "research_score_seed_then_incremental_update",
        update_after: bool = True,
        score_scopes: dict[str, dict] | None = None,
    ) -> str:
        deps = ", ".join(
            str(item.get("field") or item)
            for item in (entry.get("matrix_inputs") or [])
        )
        first = pd.Timestamp(score.index[0]).strftime("%Y-%m-%d")
        last = pd.Timestamp(score.index[-1]).strftime("%Y-%m-%d")
        if update_after:
            boundary_note = (
                "本 cache 由已验收 research score 初始化, 后续仍由\n"
                "`data/pipeline/sources/factor_standard/pipeline.py` 维护.\n"
                f"增量更新走 `pipeline.update_factor({factor_code!r})`."
            )
        else:
            boundary_note = (
                "本 cache 由 score seed 初始化, 当前不做增量追平, 不通过 FactorRunner 重算.\n"
                "后续如需进入持续维护, 需重新走标准更新流程并补齐验证 gate."
            )
        scope_lines = ""
        if score_scopes:
            rows = []
            for name, payload in sorted(score_scopes.items()):
                rows.append(
                    f"- {name}: {payload.get('source')} "
                    f"shape={payload.get('shape')} "
                    f"date={payload.get('first_date')}~{payload.get('last_date')}"
                )
            scope_lines = "\n## Score scopes\n\n" + "\n".join(rows) + "\n"
        factor_name = (
            entry.get("display_name")
            or entry.get("factor_name")
            or entry.get("name")
            or factor_code
        )
        return f"""# {factor_code} cache meta

> 上游: [[cache/README|缓存总览]] · 下游: [[cache/README|标准 cache 消费入口]]

## Lineage

- factor_code: {factor_code}
- factor_name: {factor_name}
{self._anchor_lines(entry.get("standard_path"))}
- user: {entry.get("user")}
- origin: {entry.get("origin")}
- category: {entry.get("category")}
- seed_policy: {seed_policy}
- source_score: {source_score}
- source_label: {source_label or "N/A"}
- source_round: {source_round or "N/A"}

## Dependencies

{deps}

## Run info

- mode: seed
- shape: {score.shape}
- first_date: {first}
- last_date: {last}
- coverage_mean: {coverage_mean:.4f}
{scope_lines}

## 增量边界

{boundary_note}
"""

    def _write_cache_registry(self, cache_dir: Path, entry: dict, all_results: dict,
                              start: str | None, end: str | None, *, mode: str) -> None:
        """记录运行结果到 StateIndex."""
        factor_code = str(entry.get("factor_code") or "")

        # 取最新 last_date (跨所有 Factor 类)
        last_dates = []
        for sub in (cache_dir, *cache_dir.iterdir()):
            if not sub.is_dir():
                continue
            score = sub / "score.parquet"
            if score.exists():
                df = pd.read_parquet(score)
                if len(df):
                    last_dates.append(str(df.index[-1]))
        last_date = max(last_dates) if last_dates else None

        from quant_core.state_index import actions as si_actions
        si_actions.record_pipeline_run(
            "factor_standard", factor_code,
            run_mode=mode,
            start_date=start or "",
            end_date=last_date or end or "",
            status="success",
            detail={"factors_results": all_results} if all_results else None,
        )

        # 触发 cache 扫描更新缓存快照
        try:
            from quant_core.state_index.scanner import scan_cache
            scan_cache()
        except Exception:
            pass
