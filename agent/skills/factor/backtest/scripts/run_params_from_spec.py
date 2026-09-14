"""Resolve explicit score/backtest parameters from SPEC.7.

The backtest skill has two deterministic execution steps:

1. ``FactorRunner.run_many`` computes score panels.
2. ``run_score_backtest`` consumes score panels and writes standard backtest
   DataFrame outputs.

This module is the skill boundary that turns SPEC.7 plus CLI overrides into
score/backtest parameter sets plus runtime artifact inputs. It intentionally reads the structured tables from
``agent/skills/factor/spec/templates/backtest_params.md`` and does not infer
legacy ``horizons`` style parameters.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quant_core.factor.backtest import (
    DEFAULT_BENCHMARK_NAME,
    DEFAULT_RQ_ADJ_FACTOR_FIELD,
    DEFAULT_RQ_CLOSE_FIELD,
    DEFAULT_RQ_LISTED_DATE_FIELD,
    DEFAULT_RQ_SIZE_FIELD,
    DEFAULT_RQ_ST_FIELD,
    DEFAULT_RQ_SUSPENDED_FIELD,
    DEFAULT_RQ_TRADEABLE_FIELD,
    FactorScoreBacktestParams,
)

EMPTY_VALUES = {"", "-", "—", "none", "null", "nan", "无", "空", "未设置", "n/a"}
NO_ADJ_FACTOR_VALUES = {
    "raw",
    "unadjusted",
    "no_adjust",
    "no_adj",
    "disable_adj",
    "disable",
    "disabled",
    "不复权",
    "不后复权",
    "原始收盘价",
    "原始价格",
}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class ScoreRunParams:
    """Parameters passed to ``FactorRunner.run_many``."""

    start: str | None = None
    end: str | None = None
    universe: str | None = "all_market"
    ids: tuple[str, ...] = ()
    skip_post: tuple[str, ...] = ()
    close_field: str | None = DEFAULT_RQ_CLOSE_FIELD
    adj_factor_field: str | None = DEFAULT_RQ_ADJ_FACTOR_FIELD
    sources: dict[str, str] = field(default_factory=dict)

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.start:
            errors.append("score.start is required in SPEC.7")
        elif _looks_placeholder(self.start) or not DATE_RE.match(str(self.start)):
            errors.append(f"score.start must be a concrete YYYY-MM-DD date, got {self.start!r}")
        if not self.end:
            errors.append("score.end is required in SPEC.7")
        elif _looks_placeholder(self.end) or not DATE_RE.match(str(self.end)):
            errors.append(f"score.end must be a concrete YYYY-MM-DD date, got {self.end!r}")
        if self.ids and self.universe:
            errors.append("score.ids and score.universe are mutually exclusive")
        if not self.ids and not self.universe:
            errors.append("score.universe or score.ids is required in SPEC.7")
        if self.universe and _looks_placeholder(self.universe):
            errors.append(f"score.universe must be concrete, got {self.universe!r}")
        if not self.close_field:
            errors.append("score.close_field is required for runner universe/date alignment")
        return errors

    def require_valid(self) -> None:
        errors = self.validate()
        if errors:
            raise ValueError("; ".join(errors))

    def to_runner_kwargs(self) -> dict[str, Any]:
        self.require_valid()
        kwargs: dict[str, Any] = {
            "start": self.start,
            "end": self.end,
            "universe": self.universe if not self.ids else None,
        }
        if self.ids:
            kwargs["ids"] = list(self.ids)
        if self.skip_post:
            kwargs["skip_post"] = set(self.skip_post)
        return kwargs

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "end": self.end,
            "universe": self.universe,
            "ids": list(self.ids),
            "skip_post": list(self.skip_post),
            "close_field": self.close_field,
            "adj_factor_field": self.adj_factor_field,
            "sources": dict(self.sources),
        }


@dataclass(frozen=True)
class FactorRunParams:
    """Resolved score and standard backtest parameter sets."""

    score: ScoreRunParams
    backtest: FactorScoreBacktestParams
    runtime: RuntimeRunParams
    raw_spec: dict[str, dict[str, Any]] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)

    @property
    def rebalance_period(self) -> int:
        return int(self.backtest.rebalance_period)

    def validate(self) -> list[str]:
        errors = self.score.validate()
        try:
            self.backtest.validate()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"backtest params invalid: {exc}")
        if self.backtest.rebalance_period <= 0:
            errors.append("backtest.rebalance_period is required in SPEC.7")
        if self.backtest.start and (_looks_placeholder(self.backtest.start) or not DATE_RE.match(str(self.backtest.start))):
            errors.append(f"backtest.start must be a concrete YYYY-MM-DD date, got {self.backtest.start!r}")
        if self.backtest.end and (_looks_placeholder(self.backtest.end) or not DATE_RE.match(str(self.backtest.end))):
            errors.append(f"backtest.end must be a concrete YYYY-MM-DD date, got {self.backtest.end!r}")
        if self.backtest.universe and _looks_placeholder(self.backtest.universe):
            errors.append(f"backtest.universe must be concrete, got {self.backtest.universe!r}")
        for group in ("score", "backtest"):
            source_key = f"{group}.adj_factor_field"
            if not self.sources.get(source_key, ""):
                errors.append(f"{source_key} resolution source is missing")
        for name in ("winsorize_sigma", "standardize"):
            source_key = f"backtest.{name}"
            source = self.sources.get(source_key, "")
            item = self.raw_spec.get("backtest", {}).get(name, {})
            raw_value = item.get("raw_value", item.get("value"))
            if not source:
                errors.append(
                    f"{source_key} must be explicit in SPEC.7 "
                    "(use a concrete value or explicit no-op such as None/none)"
                )
            elif not source.startswith("CLI") and not _has_explicit_value(raw_value):
                errors.append(
                    f"{source_key} has no explicit current value in SPEC.7 "
                    "(write rank_pct/zscore/minmax/none for standardize; sigma or None for winsorize_sigma)"
                )
        errors.extend(self.runtime.validate())
        return errors

    def require_valid(self) -> None:
        errors = self.validate()
        if errors:
            raise ValueError("; ".join(errors))

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score.to_dict(),
            "backtest": self.backtest.to_dict(),
            "runtime": self.runtime.to_dict(),
            "sources": dict(self.sources),
        }


@dataclass(frozen=True)
class RuntimeRunParams:
    """Runtime inputs declared by SPEC.7 for model/checkpoint factors."""

    training_mode: str = "none"
    runtime_env: str = "local"
    artifact_inputs: tuple[str, ...] = ()
    required_env: tuple[str, ...] = ()
    notes: str = ""
    sources: dict[str, str] = field(default_factory=dict)

    def validate(self) -> list[str]:
        errors: list[str] = []
        mode = (self.training_mode or "none").lower()
        if mode not in {"none", "inference_only", "train_and_infer", "train_only"}:
            errors.append(f"runtime.training_mode invalid: {self.training_mode!r}")
        if mode == "inference_only" and not self.artifact_inputs:
            errors.append("runtime.artifact_inputs is required when training_mode=inference_only")
        return errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "training_mode": self.training_mode,
            "runtime_env": self.runtime_env,
            "artifact_inputs": list(self.artifact_inputs),
            "required_env": list(self.required_env),
            "notes": self.notes,
            "sources": dict(self.sources),
        }


def _clean_cell(value: str) -> str:
    value = value.strip()
    value = re.sub(r"^`|`$", "", value)
    value = value.replace("<br>", " ").replace("<br/>", " ")
    return value.strip()


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    return str(value).strip().strip("`").lower() in EMPTY_VALUES


def _looks_placeholder(value: Any) -> bool:
    if value is None:
        return False
    s = str(value)
    return "YYYY" in s or "..." in s or " / " in s or "` / `" in s


def _split_csv(value: str | None) -> tuple[str, ...]:
    if _is_empty(value):
        return ()
    return tuple(x.strip().strip("`") for x in re.split(r"[,，]", str(value)) if x.strip())


def _parse_bool(value: Any) -> bool | None:
    if _is_empty(value):
        return None
    s = str(value).strip().strip("`").lower()
    if s in {"true", "yes", "y", "1", "是", "启用"}:
        return True
    if s in {"false", "no", "n", "0", "否", "关闭"}:
        return False
    return None


def _parse_int(value: Any) -> int | None:
    if _is_empty(value):
        return None
    match = re.search(r"-?\d+", str(value))
    return int(match.group(0)) if match else None


def _parse_float(value: Any) -> float | None:
    if _is_empty(value):
        return None
    if str(value).strip().strip("`").lower() == "none":
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", str(value))
    return float(match.group(0)) if match else None


def _parse_lags(value: Any) -> tuple[int, ...] | None:
    if _is_empty(value):
        return None
    values = tuple(int(x) for x in re.findall(r"\d+", str(value)))
    return values or None


def _parse_standardize(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip().strip("`").lower()
    if s in {"none", "no", "false", "不做", "无", "关闭"}:
        return "none"
    if s in {"", "-", "—", "null", "nan", "未设置", "n/a"}:
        return None
    return s


def _has_explicit_value(value: Any) -> bool:
    if value is None:
        return False
    if _looks_placeholder(value):
        return False
    s = str(value).strip().strip("`").lower()
    return s not in {"", "-", "—", "null", "nan", "未设置", "n/a"}


def _parse_value(value: str) -> Any:
    value = _clean_cell(value)
    if _is_empty(value):
        return None
    lower = value.lower()
    if lower in {"true", "false", "yes", "no", "是", "否"}:
        return _parse_bool(value)
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    if re.fullmatch(r"-?\d+\.\d+", value):
        return float(value)
    return value


def _as_str_or_none(value: Any) -> str | None:
    if _is_empty(value):
        return None
    return str(value)


def _is_no_adjust_adj_factor(value: Any) -> bool:
    if value is None:
        return False
    s = str(value).strip().strip("`").lower()
    return s in NO_ADJ_FACTOR_VALUES


def _resolve_adj_factor_field(
    raw_item: dict[str, Any],
    *,
    cli_value: str | None,
    disable_adj_factor: bool,
    source_prefix: str,
    sources: dict[str, str],
) -> str | None:
    if disable_adj_factor:
        sources["adj_factor_field"] = "CLI:--disable-adj-factor"
        return None
    if cli_value is not None:
        sources["adj_factor_field"] = "CLI:--adj-factor-field"
        return cli_value

    raw_value = raw_item.get("raw_value", raw_item.get("value")) if raw_item else None
    parsed_value = raw_item.get("value") if raw_item else None
    if _is_no_adjust_adj_factor(raw_value):
        sources["adj_factor_field"] = f"{source_prefix}:explicit_no_adjust"
        return None
    if not _is_empty(parsed_value):
        sources["adj_factor_field"] = raw_item.get("source") or "SPEC.7"
        return str(parsed_value)

    sources["adj_factor_field"] = "AQH default:ricequant adjusted close"
    return DEFAULT_RQ_ADJ_FACTOR_FIELD


def _extract_spec7(text: str) -> str:
    match = re.search(r"^##\s*(?:SPEC\.)?7\b.*?(?=^##\s*(?:SPEC\.)?\d+\b|\Z)", text, flags=re.M | re.S)
    if not match:
        raise ValueError("SPEC.md 缺少 `## 7 Backtest参数表`; 请按 templates/backtest_params.md 补齐")
    return match.group(0)


def parse_spec7_backtest_params(spec_md: str | Path) -> dict[str, dict[str, dict[str, Any]]]:
    """Parse SPEC.7 score/backtest tables into raw values and source labels."""

    if isinstance(spec_md, Path):
        text = spec_md.read_text(encoding="utf-8")
    elif isinstance(spec_md, str) and "\n" not in spec_md and len(spec_md) < 500 and Path(spec_md).exists():
        text = Path(spec_md).read_text(encoding="utf-8")
    else:
        text = str(spec_md)
    section = _extract_spec7(text)
    parsed: dict[str, dict[str, dict[str, Any]]] = {"score": {}, "backtest": {}, "runtime": {}}
    current: str | None = None
    headers: list[str] = []

    for line in section.splitlines():
        stripped = line.strip()
        if stripped.startswith("###"):
            title = stripped.lower()
            if "backtest" in title or "factorscorebacktestparams" in title:
                current = "backtest"
            elif "runtime" in title or "运行时" in title or "artifact" in title or "checkpoint" in title:
                current = "runtime"
            elif "score" in title or "factorrunner" in title:
                current = "score"
            else:
                current = None
            headers = []
            continue
        if current is None or not stripped.startswith("|"):
            continue
        cells = [_clean_cell(c) for c in stripped.strip("|").split("|")]
        if not cells or all(set(c) <= {"-", ":"} for c in cells):
            continue
        if cells[0] in {"参数", "parameter"}:
            headers = cells
            continue
        if not headers or len(cells) < 2:
            continue
        name = _clean_cell(cells[0])
        if not name:
            continue
        value_idx = headers.index("当前值") if "当前值" in headers else 1
        source_idx = headers.index("来源") if "来源" in headers else -1
        value = cells[value_idx] if value_idx < len(cells) else ""
        source = cells[source_idx] if source_idx >= 0 and source_idx < len(cells) else ""
        raw_value = _clean_cell(value)
        parsed_value = (
            _parse_standardize(raw_value)
            if current == "backtest" and name == "standardize"
            else _parse_value(raw_value)
        )
        parsed[current][name] = {
            "value": parsed_value,
            "raw_value": raw_value,
            "source": source or "SPEC.7",
        }
    return parsed


def _override(sources: dict[str, str], name: str, value: Any, cli_value: Any, label: str) -> Any:
    if cli_value is None:
        return value
    if isinstance(cli_value, str) and cli_value == "":
        return value
    sources[name] = label
    return cli_value


def build_factor_run_params_from_spec(
    spec_md: str | Path,
    *,
    start: str | None = None,
    end: str | None = None,
    universe: str | None = None,
    ids: str | None = None,
    skip_post: str | None = None,
    rebalance_mode: str | None = None,
    rebalance_period: int | None = None,
    entry_lag: int | None = None,
    n_groups: int | None = None,
    direction: str | None = None,
    benchmark: str | None = None,
    benchmark_field: str | None = None,
    backtest_universe: str | None = None,
    fuzzy_rebalance_start: bool | None = None,
    winsorize_sigma: float | None = None,
    standardize: str | None = None,
    neutralize_industry: bool | None = None,
    neutralize_size: bool | None = None,
    industry_scheme: str | None = None,
    industry_field: str | None = None,
    size_field: str | None = None,
    min_listing_days: int | None = None,
    exclude_st: bool | None = None,
    exclude_suspended: bool | None = None,
    exclude_untradeable: bool | None = None,
    close_field: str | None = None,
    adj_factor_field: str | None = None,
    disable_adj_factor: bool = False,
    tradeable_field: str | None = None,
    st_field: str | None = None,
    suspended_field: str | None = None,
    listed_date_field: str | None = None,
    autocorr_lags: str | None = None,
    require_universe_preprocess: bool | None = None,
    barra_fields: str | None = None,
    engine: str | None = None,
    constraints: str | None = None,
) -> FactorRunParams:
    raw = parse_spec7_backtest_params(spec_md)
    score_raw = raw["score"]
    bt_raw = raw["backtest"]
    runtime_raw = raw.get("runtime", {})
    sources: dict[str, str] = {}

    def sv(name: str) -> Any:
        item = score_raw.get(name, {})
        if item.get("source"):
            sources[f"score.{name}"] = item["source"]
        return item.get("value")

    def bv(name: str) -> Any:
        item = bt_raw.get(name, {})
        if item.get("source"):
            sources[f"backtest.{name}"] = item["source"]
        return item.get("value")

    def rv(name: str) -> Any:
        item = runtime_raw.get(name, {})
        if item.get("source"):
            sources[f"runtime.{name}"] = item["source"]
        return item.get("value")

    score_sources: dict[str, str] = {}
    score_start = _override(score_sources, "start", sv("start"), start, "CLI:--start")
    score_end = _override(score_sources, "end", sv("end"), end, "CLI:--end")
    score_universe = _override(score_sources, "universe", sv("universe") or "all_market", universe, "CLI:--universe")
    score_ids = _split_csv(_override(score_sources, "ids", sv("ids"), ids, "CLI:--ids"))
    if score_ids:
        score_universe = None
    score_skip_post = _split_csv(_override(score_sources, "skip_post", sv("skip_post"), skip_post, "CLI:--skip-post"))

    score_close = _override(score_sources, "close_field", sv("close_field"), close_field, "CLI:--close-field")
    if not score_close:
        score_close = DEFAULT_RQ_CLOSE_FIELD
        score_sources["close_field"] = "default:ricequant"
    _ = sv("adj_factor_field")
    score_adj = _resolve_adj_factor_field(
        score_raw.get("adj_factor_field", {}),
        cli_value=adj_factor_field,
        disable_adj_factor=disable_adj_factor,
        source_prefix="SPEC.7",
        sources=score_sources,
    )

    score_params = ScoreRunParams(
        start=str(score_start) if score_start else None,
        end=str(score_end) if score_end else None,
        universe=str(score_universe) if score_universe else None,
        ids=score_ids,
        skip_post=score_skip_post,
        close_field=str(score_close) if score_close else None,
        adj_factor_field=str(score_adj) if score_adj else None,
        sources={k: score_sources.get(k, sources.get(f"score.{k}", "SPEC.7")) for k in (
            "start", "end", "universe", "ids", "skip_post", "close_field", "adj_factor_field"
        )},
    )

    bt_sources: dict[str, str] = {}
    resolved_rebalance_mode = _override(
        bt_sources,
        "rebalance_mode",
        bv("rebalance_mode") or "month_end",
        rebalance_mode,
        "CLI:--rebalance-mode",
    )
    resolved_rebalance = _parse_int(_override(bt_sources, "rebalance_period", bv("rebalance_period"), rebalance_period, "CLI:--rebalance-period"))
    resolved_entry_lag = _parse_int(_override(bt_sources, "entry_lag", bv("entry_lag"), entry_lag, "CLI:--entry-lag"))
    resolved_n_groups = _parse_int(_override(bt_sources, "n_groups", bv("n_groups"), n_groups, "CLI:--n-groups"))
    resolved_direction = _override(bt_sources, "direction", bv("direction"), direction, "CLI:--direction")
    resolved_benchmark = _override(bt_sources, "benchmark", bv("benchmark") or DEFAULT_BENCHMARK_NAME, benchmark, "CLI:--benchmark")
    resolved_benchmark_field = _override(bt_sources, "benchmark_field", bv("benchmark_field"), benchmark_field, "CLI:--benchmark-field")
    resolved_bt_universe = _override(bt_sources, "universe", bv("universe") or score_params.universe, backtest_universe, "CLI:--backtest-universe")
    resolved_bt_start = _override(bt_sources, "start", bv("start") or score_params.start, start, "CLI:--start")
    resolved_bt_end = _override(bt_sources, "end", bv("end") or score_params.end, end, "CLI:--end")
    resolved_fuzzy = _parse_bool(_override(bt_sources, "fuzzy_rebalance_start", bv("fuzzy_rebalance_start"), fuzzy_rebalance_start, "CLI:--fuzzy-rebalance-start"))
    winsor_specified = "winsorize_sigma" in bt_raw or winsorize_sigma is not None
    resolved_winsor = _parse_float(_override(bt_sources, "winsorize_sigma", bv("winsorize_sigma"), winsorize_sigma, "CLI:--winsorize-sigma"))
    if standardize is not None:
        resolved_standardize = _parse_standardize(standardize)
        bt_sources["standardize"] = "CLI:--standardize"
    elif "standardize" in bt_raw:
        _ = bv("standardize")
        resolved_standardize = _parse_standardize(bt_raw["standardize"].get("raw_value", bt_raw["standardize"].get("value")))
    else:
        resolved_standardize = None
    resolved_neutralize = _parse_bool(_override(bt_sources, "neutralize_industry", bv("neutralize_industry"), neutralize_industry, "CLI:--neutralize-industry"))
    resolved_neutralize_size = _parse_bool(_override(bt_sources, "neutralize_size", bv("neutralize_size"), neutralize_size, "CLI:--neutralize-size"))
    min_listing_specified = "min_listing_days" in bt_raw or min_listing_days is not None
    exclude_st_specified = "exclude_st" in bt_raw or exclude_st is not None
    exclude_suspended_specified = "exclude_suspended" in bt_raw or exclude_suspended is not None
    resolved_min_listing = _parse_int(_override(bt_sources, "min_listing_days", bv("min_listing_days"), min_listing_days, "CLI:--min-listing-days"))
    resolved_exclude_st = _parse_bool(_override(bt_sources, "exclude_st", bv("exclude_st"), exclude_st, "CLI:--exclude-st"))
    resolved_exclude_suspended = _parse_bool(_override(bt_sources, "exclude_suspended", bv("exclude_suspended"), exclude_suspended, "CLI:--exclude-suspended"))
    if not min_listing_specified:
        resolved_min_listing = 60
        bt_sources["min_listing_days"] = "AQH standard backtest default"
    if not exclude_st_specified:
        resolved_exclude_st = True
        bt_sources["exclude_st"] = "AQH standard backtest default"
    if not exclude_suspended_specified:
        resolved_exclude_suspended = True
        bt_sources["exclude_suspended"] = "AQH standard backtest default"
    resolved_exclude_untradeable = _parse_bool(_override(bt_sources, "exclude_untradeable", bv("exclude_untradeable"), exclude_untradeable, "CLI:--exclude-untradeable"))
    resolved_require_pre = _parse_bool(_override(bt_sources, "require_universe_preprocess", bv("require_universe_preprocess"), require_universe_preprocess, "CLI:--require-universe-preprocess"))
    resolved_lags = _parse_lags(_override(bt_sources, "autocorr_lags", bv("autocorr_lags"), autocorr_lags, "CLI:--autocorr-lags"))
    _raw_barra = _override(bt_sources, "barra_fields", bv("barra_fields"), barra_fields, "CLI:--barra-fields")
    # "none" / "off" 显式关闭风格归因 (空串被 _override 视为"未传", 故需要一个显式关键字)
    resolved_barra = () if str(_raw_barra or "").strip().lower() in ("none", "off") else _split_csv(_raw_barra)
    resolved_engine = _override(bt_sources, "engine", bv("engine"), engine, "CLI:--engine")
    resolved_constraints = _override(bt_sources, "constraints", bv("constraints"), constraints, "CLI:--constraints")
    resolved_constraints = _as_str_or_none(resolved_constraints)
    if resolved_constraints and resolved_constraints.strip().startswith("{"):
        resolved_constraints = json.loads(resolved_constraints)

    bt_close = _override(bt_sources, "close_field", bv("close_field") or score_params.close_field, close_field, "CLI:--close-field")
    _ = bv("adj_factor_field")
    bt_adj = _resolve_adj_factor_field(
        bt_raw.get("adj_factor_field", {}),
        cli_value=adj_factor_field,
        disable_adj_factor=disable_adj_factor,
        source_prefix="SPEC.7",
        sources=bt_sources,
    )

    industry_scheme_value = _override(bt_sources, "industry_scheme", bv("industry_scheme"), industry_scheme, "CLI:--industry-scheme")
    industry_field_value = _override(bt_sources, "industry_field", bv("industry_field"), industry_field, "CLI:--industry-field")
    size_field_value = _override(bt_sources, "size_field", bv("size_field") or DEFAULT_RQ_SIZE_FIELD, size_field, "CLI:--size-field")
    tradeable_field_value = _override(bt_sources, "tradeable_field", bv("tradeable_field") or DEFAULT_RQ_TRADEABLE_FIELD, tradeable_field, "CLI:--tradeable-field")
    st_field_value = _override(bt_sources, "st_field", bv("st_field") or DEFAULT_RQ_ST_FIELD, st_field, "CLI:--st-field")
    suspended_field_value = _override(bt_sources, "suspended_field", bv("suspended_field") or DEFAULT_RQ_SUSPENDED_FIELD, suspended_field, "CLI:--suspended-field")
    listed_date_field_value = _override(bt_sources, "listed_date_field", bv("listed_date_field") or DEFAULT_RQ_LISTED_DATE_FIELD, listed_date_field, "CLI:--listed-date-field")

    params = FactorScoreBacktestParams(
        rebalance_mode=str(resolved_rebalance_mode or "month_end"),
        rebalance_period=int(resolved_rebalance or 0),
        entry_lag=int(resolved_entry_lag if resolved_entry_lag is not None else 1),
        n_groups=int(resolved_n_groups if resolved_n_groups is not None else 10),
        direction=str(resolved_direction or "high"),
        benchmark=str(resolved_benchmark or DEFAULT_BENCHMARK_NAME),
        benchmark_field=str(resolved_benchmark_field) if resolved_benchmark_field else None,
        universe=str(resolved_bt_universe) if resolved_bt_universe else None,
        start=str(resolved_bt_start) if resolved_bt_start else None,
        end=str(resolved_bt_end) if resolved_bt_end else None,
        fuzzy_rebalance_start=True if resolved_fuzzy is None else bool(resolved_fuzzy),
        winsorize_sigma=resolved_winsor if winsor_specified else 3.0,
        standardize=str(resolved_standardize if resolved_standardize is not None else "none"),
        neutralize_industry=bool(resolved_neutralize) if resolved_neutralize is not None else False,
        neutralize_size=bool(resolved_neutralize_size) if resolved_neutralize_size is not None else False,
        industry_scheme=_as_str_or_none(industry_scheme_value),
        industry_field=_as_str_or_none(industry_field_value),
        size_field=_as_str_or_none(size_field_value),
        min_listing_days=resolved_min_listing,
        exclude_st=bool(resolved_exclude_st) if resolved_exclude_st is not None else True,
        exclude_suspended=bool(resolved_exclude_suspended) if resolved_exclude_suspended is not None else True,
        exclude_untradeable=True if resolved_exclude_untradeable is None else bool(resolved_exclude_untradeable),
        close_field=str(bt_close or DEFAULT_RQ_CLOSE_FIELD),
        adj_factor_field=str(bt_adj) if bt_adj else None,
        tradeable_field=_as_str_or_none(tradeable_field_value),
        st_field=_as_str_or_none(st_field_value),
        suspended_field=_as_str_or_none(suspended_field_value),
        listed_date_field=_as_str_or_none(listed_date_field_value),
        autocorr_lags=resolved_lags or (1, 5, 20),
        require_universe_preprocess=True if resolved_require_pre is None else bool(resolved_require_pre),
        barra_fields=resolved_barra or None,
        engine=str(_as_str_or_none(resolved_engine) or "rqalpha").lower(),
        constraints=resolved_constraints or None,
    )

    runtime_sources: dict[str, str] = {}
    runtime_params = RuntimeRunParams(
        training_mode=str(_override(runtime_sources, "training_mode", rv("training_mode") or "none", None, "") or "none"),
        runtime_env=str(_override(runtime_sources, "runtime_env", rv("runtime_env") or "local", None, "") or "local"),
        artifact_inputs=_split_csv(str(rv("artifact_inputs") or "")),
        required_env=_split_csv(str(rv("required_env") or "")),
        notes=str(rv("notes") or ""),
        sources={k: runtime_sources.get(k, sources.get(f"runtime.{k}", "SPEC.7")) for k in (
            "training_mode", "runtime_env", "artifact_inputs", "required_env", "notes"
        )},
    )

    merged_sources = dict(sources)
    merged_sources.update({f"score.{k}": v for k, v in score_params.sources.items()})
    merged_sources.update({f"backtest.{k}": v for k, v in bt_sources.items()})
    merged_sources.update({f"runtime.{k}": v for k, v in runtime_params.sources.items()})
    return FactorRunParams(score=score_params, backtest=params, runtime=runtime_params, raw_spec=raw, sources=merged_sources)


def _add_common_overrides(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument("--universe", default=None, help="score universe override")
    parser.add_argument("--ids", default=None, help="Comma-separated explicit ids for score calculation")
    parser.add_argument("--skip-post", default=None, help="Comma-separated post-processing step names to skip")
    parser.add_argument(
        "--rebalance-mode",
        default=None,
        choices=["month_end", "week_end", "fixed_interval"],
    )
    parser.add_argument("--rebalance-period", type=int, default=None)
    parser.add_argument("--entry-lag", type=int, default=None)
    parser.add_argument("--n-groups", type=int, default=None)
    parser.add_argument("--direction", default=None, choices=["high", "low", "ascending", "descending"])
    parser.add_argument("--benchmark", default=None)
    parser.add_argument("--benchmark-field", default=None)
    parser.add_argument("--backtest-universe", default=None)
    parser.add_argument("--fuzzy-rebalance-start", type=_parse_bool, default=None)
    parser.add_argument("--winsorize-sigma", type=float, default=None)
    parser.add_argument("--standardize", default=None, choices=["rank_pct", "zscore", "minmax", "none"])
    parser.add_argument("--neutralize-industry", type=_parse_bool, default=None)
    parser.add_argument("--neutralize-size", type=_parse_bool, default=None)
    parser.add_argument("--industry-scheme", default=None)
    parser.add_argument("--industry-field", default=None)
    parser.add_argument("--size-field", default=None)
    parser.add_argument("--min-listing-days", type=int, default=None)
    parser.add_argument("--exclude-st", type=_parse_bool, default=None)
    parser.add_argument("--exclude-suspended", type=_parse_bool, default=None)
    parser.add_argument("--exclude-untradeable", type=_parse_bool, default=None)
    parser.add_argument("--close-field", default=None)
    parser.add_argument("--adj-factor-field", default=None)
    parser.add_argument("--disable-adj-factor", action="store_true")
    parser.add_argument("--tradeable-field", default=None)
    parser.add_argument("--st-field", default=None)
    parser.add_argument("--suspended-field", default=None)
    parser.add_argument("--listed-date-field", default=None)
    parser.add_argument("--autocorr-lags", default=None)
    parser.add_argument("--require-universe-preprocess", type=_parse_bool, default=None)
    parser.add_argument("--barra-fields", default=None, help="Barra/CNE5 风格暴露 matrix 名, 逗号分隔; 覆盖 SPEC.7 barra_fields")
    parser.add_argument("--engine", default=None, choices=[None, "rqalpha", "lightbacktest"], help="执行引擎: rqalpha (逐单撮合) | lightbacktest (向量化轻量引擎); 覆盖 SPEC.7 engine")
    parser.add_argument("--constraints", default=None, help="回测约束: optimistic | realistic | strict | JSON dict; 覆盖 SPEC.7 constraints")


def params_from_args(args: argparse.Namespace) -> FactorRunParams:
    return build_factor_run_params_from_spec(
        args.spec_md,
        start=args.start,
        end=args.end,
        universe=args.universe,
        ids=args.ids,
        skip_post=args.skip_post,
        rebalance_mode=args.rebalance_mode,
        rebalance_period=args.rebalance_period,
        entry_lag=args.entry_lag,
        n_groups=args.n_groups,
        direction=args.direction,
        benchmark=args.benchmark,
        benchmark_field=args.benchmark_field,
        backtest_universe=args.backtest_universe,
        fuzzy_rebalance_start=args.fuzzy_rebalance_start,
        winsorize_sigma=args.winsorize_sigma,
        standardize=args.standardize,
        neutralize_industry=args.neutralize_industry,
        neutralize_size=args.neutralize_size,
        industry_scheme=args.industry_scheme,
        industry_field=args.industry_field,
        size_field=args.size_field,
        min_listing_days=args.min_listing_days,
        exclude_st=args.exclude_st,
        exclude_suspended=args.exclude_suspended,
        exclude_untradeable=args.exclude_untradeable,
        close_field=args.close_field,
        adj_factor_field=args.adj_factor_field,
        disable_adj_factor=args.disable_adj_factor,
        tradeable_field=args.tradeable_field,
        st_field=args.st_field,
        suspended_field=args.suspended_field,
        listed_date_field=args.listed_date_field,
        autocorr_lags=args.autocorr_lags,
        require_universe_preprocess=args.require_universe_preprocess,
        barra_fields=args.barra_fields,
        engine=args.engine,
        constraints=args.constraints,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse SPEC.7 into score/backtest parameter sets")
    parser.add_argument("spec_md")
    parser.add_argument("--require-valid", action="store_true")
    _add_common_overrides(parser)
    args = parser.parse_args()

    params = params_from_args(args)
    if args.require_valid:
        params.require_valid()
    print(json.dumps(params.to_dict(), ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
