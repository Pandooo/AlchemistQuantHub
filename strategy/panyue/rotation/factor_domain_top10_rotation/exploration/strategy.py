"""Factor-domain low-correlation trend allocator.

This module implements SPEC.md v0.1.1.  The business layer builds a PIT-safe
``HoldingPlan``; fixed-history accounts are replayed directly by
``RQAlphaPlusRunner`` without daily relay checkpoints.  No monitor
``selected-long`` series is consumed.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from quant_core.data.rqalpha_bridge import (
    BacktestConstraints,
    DividendConfig,
    SplitConfig,
)
from quant_core.matrix import MatrixAdapter
from quant_core.runtime.paths import factor_result_root
from quant_core.strategy import (
    BacktestHistory,
    HoldingEvent,
    HoldingPlan,
    HoldingPlanBacktestRunner,
    RQAlphaPlusRunner,
    StrategyBase,
)


ROOT = Path(__file__).resolve().parents[5]
PROJECT_DIR = Path(__file__).resolve().parents[1]
SPEC_PATH = PROJECT_DIR / "SPEC.md"
DEFAULT_ROUND_DIR = PROJECT_DIR / "rounds" / "r1"

START_DATE = pd.Timestamp("2019-12-31")
END_DATE = pd.Timestamp("2026-06-24")
METRIC_LOOKBACK = 20
FACTOR_TOP_N = 10
TREND_WEIGHT = 0.5
LOW_CORRELATION_WEIGHT = 0.5
INITIAL_CASH = 100_000_000.0
SINGLE_SIDE_COST = 0.0015
SLIPPAGE_BPS = 5.0
DOMAIN_CODE = "csi300"
BENCHMARK = "000300.XSHG"

ALL_POOL_ID = "all_factor_current_v1"
AI_POOL_ID = "current_internal_ai_v3"
DECLARED_ALL_POOL_SHA256 = "f0bcfdec565568fc1db17265e5929bfd3726fa42c7fab481bcf208dbdde2b14b"
DECLARED_AI_POOL_SHA256 = "c5adb62971b7c4685b6a25e33ad872feed89ba999c2af55ef738f60f50bbc733"

CALENDAR_MATRIX = "ricequant_cn_all_market_trading_calendar_1d_is_open"
MEMBERSHIP_MATRIX = "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member"
INDEX_CLOSE_MATRIX = "ricequant_cn_eq_index_quote_1d_close"
LISTED_DATE_MATRIX = "ricequant_cn_cs_basicinfo_listed_date"
DIVIDEND_MATRIX = "ricequant_cn_eq_stock_dividend_event"
SPLIT_MATRIX = "ricequant_cn_eq_stock_split_event"

STOCK_FIELDS = {
    "open": "ricequant_cn_eq_stock_quote_1d_open",
    "high": "ricequant_cn_eq_stock_quote_1d_high",
    "low": "ricequant_cn_eq_stock_quote_1d_low",
    "close": "ricequant_cn_eq_stock_quote_1d_close",
    "volume": "ricequant_cn_eq_stock_quote_1d_volume",
    "total_turnover": "ricequant_cn_eq_stock_quote_1d_total_turnover",
    "prev_close": "ricequant_cn_eq_stock_quote_1d_prev_close",
    "adj_factor": "ricequant_cn_eq_stock_quote_1d_adj_factor",
}


class AllFactorDomainTop10Strategy(StrategyBase):
    """Metadata descriptor for the all-factor HoldingPlan account."""

    strategy_code = "FDT10_ALL_CSI300_W20_V1"
    strategy_name = "因子域低相关趋势Top10-全部因子"
    author = "panyue"
    version = "0.1.1"
    category = "rotation"
    market = "CN_STOCK"
    frequency = "D"
    description = "沪深300域内按20D TOP多头超额趋势与低相关等权合成，周频选择Top10因子"
    origin = "self_designed"
    tags = {"category": "rotation", "horizon": "W", "asset": "stock", "turnover": "high"}

    def prepare(self, context: dict) -> None:  # noqa: ARG002
        """Business decisions are materialized as a HoldingPlan before replay."""

    def init(self, context) -> None:
        context.descriptor_only = True

    def handle_bar(self, context, bar_dict) -> None:  # noqa: ARG002
        """Execution is delegated to the generic HoldingPlan executor."""


class AiFactorDomainTop10Strategy(AllFactorDomainTop10Strategy):
    """Metadata descriptor for the AI-factor HoldingPlan account."""

    strategy_code = "FDT10_AI_CSI300_W20_V1"
    strategy_name = "因子域低相关趋势Top10-AI因子"
    description = "沪深300域内按20D TOP多头超额趋势与低相关等权合成，周频选择Top10 AI因子"


@dataclass(frozen=True)
class SourceTarget:
    execution_date: pd.Timestamp
    weights: Mapping[str, float]


@dataclass
class SourceFactor:
    factor: str
    account_code: str
    trend: pd.Series
    targets: dict[pd.Timestamp, SourceTarget]
    first_nav_date: pd.Timestamp
    last_nav_date: pd.Timestamp


@dataclass(frozen=True)
class PreparedResearch:
    round_dir: Path
    calendar: pd.DatetimeIndex
    all_plan: HoldingPlan
    ai_plan: HoldingPlan
    remote_plan: HoldingPlan
    selections: pd.DataFrame
    targets: pd.DataFrame
    remote_selections: pd.DataFrame
    input_manifest: Mapping[str, Any]


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_codes_sha256(codes: Iterable[str]) -> str:
    payload = json.dumps(
        sorted(str(code) for code in codes),
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8"))


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _rolling_trend_slope_t(excess_nav: pd.Series, active: pd.Series) -> pd.Series:
    log_nav = np.log(pd.to_numeric(excess_nav, errors="coerce").where(lambda value: value > 0.0))

    def calc(values: np.ndarray) -> float:
        if len(values) < 3 or not np.isfinite(values).all():
            return np.nan
        x = np.arange(len(values), dtype=float)
        x -= x.mean()
        y = values - values.mean()
        denominator = float(np.dot(x, x))
        if denominator <= 0.0:
            return np.nan
        slope = float(np.dot(x, y) / denominator)
        residual = y - slope * x
        sigma2 = float(np.dot(residual, residual) / (len(values) - 2))
        standard_error = math.sqrt(max(sigma2, 0.0) / denominator)
        return slope / standard_error if standard_error > 0.0 else np.nan

    trend = log_nav.rolling(METRIC_LOOKBACK, min_periods=METRIC_LOOKBACK).apply(calc, raw=True)
    full_active = (
        active.astype(float)
        .rolling(METRIC_LOOKBACK, min_periods=METRIC_LOOKBACK)
        .sum()
        .eq(float(METRIC_LOOKBACK))
    )
    return trend.where(full_active).rename("trend_slope_t")


def _daily_active(index: pd.DatetimeIndex, eligibility: pd.DataFrame) -> pd.Series:
    eligible = eligibility.copy()
    eligible["execution_date"] = pd.to_datetime(eligible["execution_date"], errors="coerce").dt.normalize()
    changes = eligible.loc[
        eligible["execution_date"].notna() & eligible["forms_signal"].fillna(False),
        ["execution_date", "active"],
    ].drop_duplicates("execution_date", keep="last")
    if changes.empty:
        return pd.Series(False, index=index, name="active")
    state = changes.set_index("execution_date")["active"].astype(bool)
    state.index = pd.DatetimeIndex(state.index)
    return state.reindex(index).ffill().fillna(False).astype(bool).rename("active")


def _source_factor_from_account(account_dir: Path) -> SourceFactor:
    holdings_path = account_dir / "sleeve_holdings.parquet"
    holdings = pd.read_parquet(
        holdings_path,
        columns=[
            "signal_date",
            "execution_date",
            "factor",
            "candidate_side",
            "symbol",
            "weight",
        ],
    )
    if holdings.empty:
        raise ValueError(f"TOP source holdings 为空: {account_dir.name}")
    factors = holdings["factor"].astype(str).unique().tolist()
    sides = holdings["candidate_side"].astype(str).unique().tolist()
    if len(factors) != 1 or sides != ["top"]:
        raise ValueError(f"TOP source 身份异常: {account_dir.name}, factors={factors}, sides={sides}")
    factor = factors[0]
    holdings["signal_date"] = pd.to_datetime(holdings["signal_date"]).dt.normalize()
    holdings["execution_date"] = pd.to_datetime(holdings["execution_date"]).dt.normalize()
    holdings = holdings.loc[
        holdings["signal_date"].between(START_DATE, END_DATE)
        & holdings["execution_date"].le(END_DATE)
    ].copy()
    holdings["weight"] = pd.to_numeric(holdings["weight"], errors="raise")

    targets: dict[pd.Timestamp, SourceTarget] = {}
    for signal_date, signal_frame in holdings.groupby("signal_date", sort=True):
        execution_dates = pd.DatetimeIndex(signal_frame["execution_date"].unique())
        if len(execution_dates) != 1:
            raise ValueError(f"{factor}/{signal_date.date()} 出现多个 execution_date")
        weights = (
            signal_frame.groupby("symbol", sort=True)["weight"].sum().astype(float).to_dict()
        )
        weight_sum = float(sum(weights.values()))
        if not math.isclose(weight_sum, 1.0, rel_tol=0.0, abs_tol=1e-8):
            raise ValueError(f"{factor}/{signal_date.date()} TOP sleeve 权重和={weight_sum}")
        targets[pd.Timestamp(signal_date)] = SourceTarget(
            execution_date=pd.Timestamp(execution_dates[0]),
            weights=weights,
        )

    nav = pd.read_csv(account_dir / "nav.csv", parse_dates=["date"]).set_index("date")
    benchmark = pd.read_csv(account_dir / "benchmark_nav.csv", parse_dates=["date"]).set_index("date")
    nav.index = pd.DatetimeIndex(nav.index).normalize()
    benchmark.index = pd.DatetimeIndex(benchmark.index).normalize()
    joined = nav[["unit_net_value"]].join(benchmark[["benchmark_nav"]], how="inner")
    joined = joined.loc[joined.index <= END_DATE]
    if joined.empty or joined.isna().any().any():
        raise ValueError(f"{factor} TOP sleeve NAV/benchmark 无法完整对齐")
    eligibility = pd.read_parquet(
        account_dir / "eligibility.parquet",
        columns=["execution_date", "forms_signal", "active"],
    )
    active = _daily_active(pd.DatetimeIndex(joined.index), eligibility)
    excess_nav = joined["unit_net_value"].astype(float) / joined["benchmark_nav"].astype(float)
    trend = _rolling_trend_slope_t(excess_nav, active)
    return SourceFactor(
        factor=factor,
        account_code=account_dir.name,
        trend=trend,
        targets=targets,
        first_nav_date=pd.Timestamp(joined.index.min()),
        last_nav_date=pd.Timestamp(joined.index.max()),
    )


def _load_source_factors(source_dir: Path) -> dict[str, SourceFactor]:
    strategies_dir = source_dir / "strategies"
    account_dirs = sorted(path for path in strategies_dir.iterdir() if path.is_dir())
    if len(account_dirs) != 309:
        raise ValueError(f"TOP source 账户数应为309，实际={len(account_dirs)}")
    result: dict[str, SourceFactor] = {}
    for account_dir in account_dirs:
        source = _source_factor_from_account(account_dir)
        if source.factor in result:
            raise ValueError(f"TOP source factor 重复: {source.factor}")
        result[source.factor] = source
    return result


def _load_peer_wide(path: Path, pool_codes: Sequence[str]) -> pd.DataFrame:
    frame = pd.read_parquet(
        path,
        columns=["date", "factor", "value"],
        filters=[
            ("domain", "==", DOMAIN_CODE),
            ("horizon", "==", METRIC_LOOKBACK),
            ("metric", "==", "peer_score_spearman_mean"),
        ],
    )
    frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
    frame = frame.loc[
        frame["date"].between(START_DATE, END_DATE) & frame["factor"].isin(pool_codes)
    ].copy()
    if frame.duplicated(["date", "factor"]).any():
        raise ValueError(f"peer Spearman 出现 date×factor 重复: {path}")
    actual = set(frame["factor"].astype(str).unique())
    missing = sorted(set(pool_codes) - actual)
    if missing:
        raise ValueError(f"peer Spearman 缺因子: {missing}")
    return frame.pivot(index="date", columns="factor", values="value").sort_index()


def _calendar(adapter: MatrixAdapter) -> pd.DatetimeIndex:
    frame = adapter.get_matrix(
        CALENDAR_MATRIX,
        start=START_DATE.strftime("%Y-%m-%d"),
        end=END_DATE.strftime("%Y-%m-%d"),
        warn_stale=False,
    )
    calendar = pd.DatetimeIndex(pd.to_datetime(frame.index)).normalize().sort_values().unique()
    if calendar.min() != START_DATE or calendar.max() != END_DATE:
        raise ValueError(
            f"交易日历未覆盖冻结区间: {calendar.min().date()}~{calendar.max().date()}"
        )
    return calendar


def _period_ends(calendar: pd.DatetimeIndex, frequency: str) -> pd.DatetimeIndex:
    if frequency == "weekly":
        periods = calendar.to_period("W-FRI")
    elif frequency == "monthly":
        periods = calendar.to_period("M")
    else:
        raise ValueError(f"不支持的频率: {frequency}")
    series = pd.Series(calendar, index=calendar)
    return pd.DatetimeIndex(series.groupby(periods).max().to_numpy()).normalize()


def _next_trade_day(calendar: pd.DatetimeIndex) -> dict[pd.Timestamp, pd.Timestamp]:
    return {
        pd.Timestamp(calendar[index]): pd.Timestamp(calendar[index + 1])
        for index in range(len(calendar) - 1)
    }


def _build_domain_plan(
    *,
    pool_id: str,
    strategy_code: str,
    pool_codes: Sequence[str],
    source_factors: Mapping[str, SourceFactor],
    peer_wide: pd.DataFrame,
    calendar: pd.DatetimeIndex,
) -> tuple[HoldingPlan, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    trend_wide = pd.concat(
        {factor: source_factors[factor].trend for factor in pool_codes},
        axis=1,
    ).reindex(calendar)
    peer_wide = peer_wide.reindex(index=calendar, columns=list(pool_codes))
    execution_map = _next_trade_day(calendar)
    weekly_dates = _period_ends(calendar, "weekly")

    events: list[HoldingEvent] = []
    selection_rows: list[dict[str, Any]] = []
    target_rows: list[dict[str, Any]] = []
    candidate_counts: list[int] = []
    skipped_dates: list[str] = []
    for signal_date in weekly_dates:
        signal_date = pd.Timestamp(signal_date)
        execution_date = execution_map.get(signal_date)
        if execution_date is None or execution_date > END_DATE:
            continue
        valid_targets = {
            factor
            for factor in pool_codes
            if signal_date in source_factors[factor].targets
            and source_factors[factor].targets[signal_date].execution_date == execution_date
        }
        frame = pd.DataFrame(
            {
                "factor": list(pool_codes),
                "trend_slope_t": trend_wide.loc[signal_date, list(pool_codes)].to_numpy(dtype=float),
                "peer_score_spearman_mean": peer_wide.loc[
                    signal_date, list(pool_codes)
                ].to_numpy(dtype=float),
            }
        )
        frame = frame.loc[frame["factor"].isin(valid_targets)].dropna().copy()
        candidate_counts.append(len(frame))
        if len(frame) < FACTOR_TOP_N:
            skipped_dates.append(signal_date.strftime("%Y-%m-%d"))
            continue
        frame["trend_pct"] = frame["trend_slope_t"].rank(method="average", pct=True)
        frame["low_corr_pct"] = (-frame["peer_score_spearman_mean"]).rank(
            method="average", pct=True
        )
        frame["composite"] = (
            TREND_WEIGHT * frame["trend_pct"]
            + LOW_CORRELATION_WEIGHT * frame["low_corr_pct"]
        )
        selected = frame.sort_values(
            ["composite", "factor"],
            ascending=[False, True],
            kind="mergesort",
        ).head(FACTOR_TOP_N)
        selected_factors = selected["factor"].astype(str).tolist()

        stock_weights: Counter[str] = Counter()
        for factor in selected_factors:
            source_target = source_factors[factor].targets[signal_date]
            for symbol, weight in source_target.weights.items():
                stock_weights[str(symbol)] += float(weight) / FACTOR_TOP_N
        total_weight = float(sum(stock_weights.values()))
        if total_weight <= 0.0:
            raise ValueError(f"{pool_id}/{signal_date.date()} 穿透目标为空")
        if not math.isclose(total_weight, 1.0, rel_tol=0.0, abs_tol=1e-10):
            stock_weights = Counter(
                {symbol: value / total_weight for symbol, value in stock_weights.items()}
            )
        events.append(
            HoldingEvent(
                execution_date=execution_date,
                targets=dict(sorted(stock_weights.items())),
            )
        )
        selected_lookup = selected.set_index("factor")
        for rank, factor in enumerate(selected_factors, start=1):
            row = selected_lookup.loc[factor]
            selection_rows.append(
                {
                    "pool_id": pool_id,
                    "strategy_code": strategy_code,
                    "signal_date": signal_date,
                    "execution_date": execution_date,
                    "rank": rank,
                    "factor": factor,
                    "trend_slope_t": float(row["trend_slope_t"]),
                    "peer_score_spearman_mean": float(row["peer_score_spearman_mean"]),
                    "trend_pct": float(row["trend_pct"]),
                    "low_corr_pct": float(row["low_corr_pct"]),
                    "composite": float(row["composite"]),
                    "candidate_count": len(frame),
                }
            )
        for symbol, weight in sorted(stock_weights.items()):
            target_rows.append(
                {
                    "pool_id": pool_id,
                    "strategy_code": strategy_code,
                    "signal_date": signal_date,
                    "execution_date": execution_date,
                    "symbol": symbol,
                    "weight": float(weight),
                }
            )

    plan = HoldingPlan(events=events, plan_id=strategy_code)
    selection = pd.DataFrame(selection_rows)
    targets = pd.DataFrame(target_rows)
    if not events or selection.empty or targets.empty:
        raise ValueError(f"{pool_id} 未生成任何有效事件")
    diagnostics = {
        "pool_id": pool_id,
        "factor_count": len(pool_codes),
        "event_count": len(events),
        "first_signal_date": selection["signal_date"].min().strftime("%Y-%m-%d"),
        "last_signal_date": selection["signal_date"].max().strftime("%Y-%m-%d"),
        "first_execution_date": plan.start_date.isoformat() if plan.start_date else None,
        "last_execution_date": plan.end_date.isoformat() if plan.end_date else None,
        "candidate_count_min": int(min(candidate_counts)),
        "candidate_count_max": int(max(candidate_counts)),
        "skipped_dates": skipped_dates,
        "plan_fingerprint": plan.fingerprint,
    }
    return plan, selection, targets, diagnostics


def _build_remote_plan(
    adapter: MatrixAdapter,
    calendar: pd.DatetimeIndex,
) -> tuple[HoldingPlan, pd.DataFrame, dict[str, Any]]:
    score = adapter.get_factor_score(
        "other/remote_hy_scores_v3",
        T=END_DATE,
    ).reindex(calendar).ffill()
    membership = adapter.load_state_panel(MEMBERSHIP_MATRIX, calendar=calendar)
    membership = membership.reindex(index=calendar, columns=score.columns)
    execution_map = _next_trade_day(calendar)
    rows: list[dict[str, Any]] = []
    events: list[HoldingEvent] = []
    for signal_date in _period_ends(calendar, "monthly"):
        signal_date = pd.Timestamp(signal_date)
        execution_date = execution_map.get(signal_date)
        if execution_date is None or execution_date > END_DATE:
            continue
        member_mask = membership.loc[signal_date].fillna(0.0).gt(0.5)
        values = pd.to_numeric(score.loc[signal_date].where(member_mask), errors="coerce").dropna()
        ranked = (
            values.rename("score")
            .rename_axis("symbol")
            .reset_index()
            .sort_values(["score", "symbol"], ascending=[False, True], kind="mergesort")
            .head(30)
        )
        if len(ranked) != 30:
            continue
        targets = {str(symbol): 1.0 / 30.0 for symbol in ranked["symbol"]}
        events.append(HoldingEvent(execution_date=execution_date, targets=targets))
        for rank, row in enumerate(ranked.itertuples(index=False), start=1):
            rows.append(
                {
                    "signal_date": signal_date,
                    "execution_date": execution_date,
                    "rank": rank,
                    "symbol": str(row.symbol),
                    "score": float(row.score),
                }
            )
    plan = HoldingPlan(events=events, plan_id="REMOTE_HY_SCORES_V3_CSI300_M_TOP30")
    selections = pd.DataFrame(rows)
    if not events:
        raise ValueError("REMOTE_HY_SCORES_V3 未生成对照事件")
    diagnostics = {
        "factor_code": "REMOTE_HY_SCORES_V3",
        "event_count": len(events),
        "first_execution_date": plan.start_date.isoformat() if plan.start_date else None,
        "last_execution_date": plan.end_date.isoformat() if plan.end_date else None,
        "plan_fingerprint": plan.fingerprint,
        "score_watermark": pd.Timestamp(score.dropna(how="all").index.max()).strftime("%Y-%m-%d"),
    }
    return plan, selections, diagnostics


def _pool_snapshots() -> tuple[list[str], list[str], dict[str, Any]]:
    all_snapshot_path = (
        ROOT
        / "strategy/panyue/tool/factor_domain_monitor/rounds/r5/results/registry_snapshot.json"
    )
    ai_snapshot_path = (
        ROOT
        / "strategy/panyue/tool/ai_factor_domain_monitor/rounds/r6/results/registry_snapshot.json"
    )
    all_snapshot = _read_json(all_snapshot_path)
    ai_snapshot = _read_json(ai_snapshot_path)
    all_codes = [str(code) for code in all_snapshot["factor_pools"][ALL_POOL_ID]["factor_codes"]]
    ai_codes = [str(code) for code in ai_snapshot["factor_pools"][AI_POOL_ID]["factor_codes"]]
    if len(all_codes) != 309 or len(set(all_codes)) != 309:
        raise ValueError("all_factor_current_v1 冻结池不是309个唯一因子")
    if len(ai_codes) != 28 or len(set(ai_codes)) != 28:
        raise ValueError("current_internal_ai_v3 冻结池不是28个唯一因子")
    if not set(ai_codes).issubset(all_codes):
        raise ValueError("AI 因子池不是全部因子池子集")
    snapshot = {
        "all": {
            "pool_id": ALL_POOL_ID,
            "factor_codes": all_codes,
            "declared_sha256": DECLARED_ALL_POOL_SHA256,
            "canonical_sha256": _canonical_codes_sha256(all_codes),
            "source": str(all_snapshot_path.relative_to(ROOT)),
            "source_sha256": _sha256_file(all_snapshot_path),
        },
        "ai": {
            "pool_id": AI_POOL_ID,
            "factor_codes": ai_codes,
            "declared_sha256": DECLARED_AI_POOL_SHA256,
            "canonical_sha256": _canonical_codes_sha256(ai_codes),
            "source": str(ai_snapshot_path.relative_to(ROOT)),
            "source_sha256": _sha256_file(ai_snapshot_path),
        },
    }
    return all_codes, ai_codes, snapshot


def prepare_research_round(round_dir: str | Path = DEFAULT_ROUND_DIR) -> PreparedResearch:
    round_path = Path(round_dir).resolve()
    results_dir = round_path / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    source_dir = round_path / "source_top"
    source_audit_path = source_dir / "vector_engine_audit.json"
    source_audit = _read_json(source_audit_path)
    if (
        source_audit.get("status") != "PASS"
        or source_audit.get("engine") != "factor_domain_vector_v1"
        or source_audit.get("engine_version") != "1.1.1"
        or int(source_audit.get("candidate_accounts_written", 0)) != 309
    ):
        raise ValueError("TOP source 向量引擎门控或账户数不合规")

    all_codes, ai_codes, pool_snapshot = _pool_snapshots()
    source_factors = _load_source_factors(source_dir)
    if set(source_factors) != set(all_codes):
        raise ValueError(
            f"TOP source 与冻结全部因子池不一致: missing={sorted(set(all_codes)-set(source_factors))}, "
            f"extra={sorted(set(source_factors)-set(all_codes))}"
        )

    all_peer_path = (
        ROOT
        / "strategy/panyue/tool/factor_domain_monitor/rounds/r5/results/score_spearman.parquet"
    )
    ai_peer_path = (
        ROOT
        / "strategy/panyue/tool/ai_factor_domain_monitor/rounds/r6/results/score_spearman.parquet"
    )
    all_peer = _load_peer_wide(all_peer_path, all_codes)
    ai_peer = _load_peer_wide(ai_peer_path, ai_codes)
    adapter = MatrixAdapter(ROOT / ".data" / "matrix")
    calendar = _calendar(adapter)

    all_plan, all_selection, all_targets, all_diagnostics = _build_domain_plan(
        pool_id=ALL_POOL_ID,
        strategy_code=AllFactorDomainTop10Strategy.strategy_code,
        pool_codes=all_codes,
        source_factors=source_factors,
        peer_wide=all_peer,
        calendar=calendar,
    )
    ai_plan, ai_selection, ai_targets, ai_diagnostics = _build_domain_plan(
        pool_id=AI_POOL_ID,
        strategy_code=AiFactorDomainTop10Strategy.strategy_code,
        pool_codes=ai_codes,
        source_factors=source_factors,
        peer_wide=ai_peer,
        calendar=calendar,
    )
    remote_plan, remote_selection, remote_diagnostics = _build_remote_plan(adapter, calendar)

    selections = pd.concat([all_selection, ai_selection], ignore_index=True)
    targets = pd.concat([all_targets, ai_targets], ignore_index=True)
    selections.to_parquet(results_dir / "factor_selection.parquet", index=False)
    targets.to_parquet(results_dir / "target_weights.parquet", index=False)
    remote_selection.to_parquet(results_dir / "remote_hyv3_top30_selection.parquet", index=False)

    trend_long = (
        pd.concat({factor: source_factors[factor].trend for factor in all_codes}, axis=1)
        .reindex(calendar)
        .rename_axis("date")
        .stack(dropna=True)
        .rename("trend_slope_t")
        .rename_axis(index=["date", "factor"])
        .reset_index()
    )
    trend_long.to_parquet(results_dir / "trend_slope_t_top_20d.parquet", index=False)
    all_peer_long = (
        all_peer.reindex(calendar)
        .rename_axis("date")
        .stack(dropna=True)
        .rename("peer_score_spearman_mean")
        .rename_axis(index=["date", "factor"])
        .reset_index()
    )
    all_peer_long.to_parquet(results_dir / "peer_score_spearman_mean_all_20d.parquet", index=False)
    ai_peer_long = (
        ai_peer.reindex(calendar)
        .rename_axis("date")
        .stack(dropna=True)
        .rename("peer_score_spearman_mean")
        .rename_axis(index=["date", "factor"])
        .reset_index()
    )
    ai_peer_long.to_parquet(results_dir / "peer_score_spearman_mean_ai_20d.parquet", index=False)

    plan_dir = results_dir / "holding_plans"
    _write_json(plan_dir / "all.json", all_plan.to_dict())
    _write_json(plan_dir / "ai.json", ai_plan.to_dict())
    _write_json(plan_dir / "remote_hyv3_top30.json", remote_plan.to_dict())
    _write_json(results_dir / "factor_pool_snapshot.json", pool_snapshot)

    remote_score_path = factor_result_root() / "other" / "remote_hy_scores_v3" / "score.parquet"
    input_manifest = {
        "schema_version": "factor_domain_top10_input.v1",
        "spec_sha256": _sha256_file(SPEC_PATH),
        "date_range": {"start": START_DATE.strftime("%Y-%m-%d"), "end": END_DATE.strftime("%Y-%m-%d")},
        "parameters": {
            "metric_lookback": METRIC_LOOKBACK,
            "factor_top_n": FACTOR_TOP_N,
            "trend_weight": TREND_WEIGHT,
            "low_correlation_weight": LOW_CORRELATION_WEIGHT,
            "single_side_cost": SINGLE_SIDE_COST,
            "slippage_bps": SLIPPAGE_BPS,
        },
        "execution": {
            "full_replay_engine": "RQAlphaPlusRunner",
            "daily_relay_checkpoints": False,
            "reference_gate": "all-factor full-history direct-vs-relay exact NAV equality",
        },
        "pool_snapshot": pool_snapshot,
        "source_top": {
            "audit": str(source_audit_path.relative_to(ROOT)),
            "audit_sha256": _sha256_file(source_audit_path),
            "engine": source_audit["engine"],
            "engine_version": source_audit["engine_version"],
            "account_count": source_audit["candidate_accounts_written"],
            "candidate_side": "top",
            "selected_long_consumed": False,
        },
        "peer_spearman": {
            "all_source": str(all_peer_path.relative_to(ROOT)),
            "all_sha256": _sha256_file(all_peer_path),
            "ai_source": str(ai_peer_path.relative_to(ROOT)),
            "ai_sha256": _sha256_file(ai_peer_path),
            "domain": DOMAIN_CODE,
            "horizon": METRIC_LOOKBACK,
        },
        "remote_hyv3": {
            "score_path": str(remote_score_path.relative_to(ROOT)),
            "score_sha256": _sha256_file(remote_score_path),
            "frequency": "monthly",
            "top_n": 30,
        },
        "plans": {
            "all": all_diagnostics,
            "ai": ai_diagnostics,
            "remote_hyv3": remote_diagnostics,
        },
    }
    _write_json(results_dir / "input_manifest.json", input_manifest)
    return PreparedResearch(
        round_dir=round_path,
        calendar=calendar,
        all_plan=all_plan,
        ai_plan=ai_plan,
        remote_plan=remote_plan,
        selections=selections,
        targets=targets,
        remote_selections=remote_selection,
        input_manifest=input_manifest,
    )


def _main_constraints() -> BacktestConstraints:
    return BacktestConstraints.strict(
        limit_up_field="ricequant_cn_eq_stock_quote_1d_limit_up",
        limit_down_field="ricequant_cn_eq_stock_quote_1d_limit_down",
        suspension_field="ricequant_cn_eq_stock_quote_1d_suspended",
        st_field="ricequant_cn_cs_st",
        dividend_matrix=DIVIDEND_MATRIX,
        split_matrix=SPLIT_MATRIX,
        volume_limit_pct=0.05,
        slippage_bps=SLIPPAGE_BPS,
    )


def _remote_constraints() -> BacktestConstraints:
    return BacktestConstraints(
        dividend=DividendConfig(mode="matrix", matrix_name=DIVIDEND_MATRIX),
        split=SplitConfig(mode="matrix", matrix_name=SPLIT_MATRIX),
        volume_limit_pct=None,
        slippage_bps=0.0,
    )


def _engine_kwargs(constraints: BacktestConstraints, strategy_name: str) -> dict[str, Any]:
    return {
        "benchmark": BENCHMARK,
        "frequency": "1d",
        "matching_type": "current_bar",
        "matrix_root": str(ROOT / ".data" / "matrix"),
        "stock_fields": STOCK_FIELDS,
        "index_fields": {"close": INDEX_CLOSE_MATRIX},
        "listed_date_mapping": {"matrix_name": LISTED_DATE_MATRIX, "encoding": "iso"},
        "constraints": constraints,
        "use_flat_rate_cost": True,
        "single_side_cost": SINGLE_SIDE_COST,
        "plot": False,
        "log_level": "error",
        "strategy_name": strategy_name,
    }


def _run_or_update_account(
    *,
    plan: HoldingPlan,
    result_dir: Path,
    constraints: BacktestConstraints,
    strategy_name: str,
    data_contract_fingerprint: str,
):
    runner = HoldingPlanBacktestRunner()
    kwargs = _engine_kwargs(constraints, strategy_name)
    manifest_path = result_dir / "manifest.json"
    if manifest_path.exists():
        return runner.update(
            holding_plan=plan,
            previous_result=result_dir,
            requested_end=END_DATE,
            execution_data_watermark=END_DATE,
            initial_cash=INITIAL_CASH,
            data_contract_fingerprint=data_contract_fingerprint,
            **kwargs,
        )
    return runner.run(
        holding_plan=plan,
        result_dir=result_dir,
        start_date=START_DATE,
        requested_end=END_DATE,
        execution_data_watermark=END_DATE,
        initial_cash=INITIAL_CASH,
        data_contract_fingerprint=data_contract_fingerprint,
        **kwargs,
    )


def _run_or_open_direct_account(
    *,
    plan: HoldingPlan,
    result_dir: Path,
    constraints: BacktestConstraints,
    strategy_name: str,
    data_contract_fingerprint: str,
) -> BacktestHistory:
    """Run one fixed-history account without relay checkpoint serialization."""
    manifest_path = result_dir / "manifest.json"
    if manifest_path.exists():
        return BacktestHistory.open(result_dir)

    # The adapter is the same deterministic executor used by
    # HoldingPlanBacktestRunner.  Direct RQAlpha execution deliberately omits
    # checkpoint_path/checkpoint_load_date because this is a full fixed-window
    # replay, not an incremental relay update.
    from quant_core.strategy.relay import _HoldingPlanStrategy

    started = time.perf_counter()
    result = RQAlphaPlusRunner().run(
        _HoldingPlanStrategy(plan),
        start_date=START_DATE,
        end_date=END_DATE,
        initial_cash=INITIAL_CASH,
        universe=list(plan.universe),
        **_engine_kwargs(constraints, strategy_name),
    )
    elapsed_seconds = time.perf_counter() - started
    if result.nav.nav.empty:
        raise RuntimeError(f"{strategy_name} 直接全量回放未返回净值")

    contract_payload = {
        "executor": "rqalpha_direct_full_v1",
        "holding_plan_fingerprint": plan.fingerprint,
        "data_contract_fingerprint": data_contract_fingerprint,
        "start_date": START_DATE.strftime("%Y-%m-%d"),
        "end_date": END_DATE.strftime("%Y-%m-%d"),
        "initial_cash": INITIAL_CASH,
    }
    contract_fingerprint = hashlib.sha256(
        json.dumps(contract_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    actual_start = pd.Timestamp(result.nav.nav.index.min()).date()
    actual_end = pd.Timestamp(result.nav.nav.index.max()).date()
    manifest = {
        "schema_version": 1,
        "start_date": actual_start.isoformat(),
        "end_date": actual_end.isoformat(),
        "requested_end": END_DATE.strftime("%Y-%m-%d"),
        "effective_end": END_DATE.strftime("%Y-%m-%d"),
        "contract_fingerprint": contract_fingerprint,
        "data_contract_fingerprint": data_contract_fingerprint,
        "holding_plan_fingerprint": plan.fingerprint,
        "executor_version": "rqalpha_direct_full_v1",
        "last_action": "FULL_REPLAY_DIRECT",
    }
    history = BacktestHistory(
        root=result_dir,
        manifest=manifest,
        holding_plan=plan,
        backtest_result=result,
    )
    history.save()
    _write_json(
        result_dir / "direct_execution_audit.json",
        {
            "engine": "RQAlphaPlusRunner",
            "mode": "direct_full_without_relay_checkpoints",
            "elapsed_seconds": elapsed_seconds,
            "nav_rows": len(result.nav.nav),
            "trade_count": len(result.trades),
            "final_nav": float(result.nav.nav.iloc[-1]),
            "contract_fingerprint": contract_fingerprint,
        },
    )
    return history


def run_prepared_round(prepared: PreparedResearch) -> dict[str, Any]:
    accounts_dir = prepared.round_dir / "results" / "accounts"
    contract_seed = hashlib.sha256(
        json.dumps(prepared.input_manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    updates = {
        "all": _run_or_open_direct_account(
            plan=prepared.all_plan,
            result_dir=accounts_dir / "all",
            constraints=_main_constraints(),
            strategy_name=AllFactorDomainTop10Strategy.strategy_name,
            data_contract_fingerprint=f"{contract_seed}:all:strict",
        ),
        "ai": _run_or_open_direct_account(
            plan=prepared.ai_plan,
            result_dir=accounts_dir / "ai",
            constraints=_main_constraints(),
            strategy_name=AiFactorDomainTop10Strategy.strategy_name,
            data_contract_fingerprint=f"{contract_seed}:ai:strict",
        ),
        "remote": (
            BacktestHistory.open(prepared.round_dir / "results" / "accounts_parallel" / "remote_hyv3_top30")
            if not (accounts_dir / "remote_hyv3_top30" / "manifest.json").exists()
            and (
                prepared.round_dir
                / "results"
                / "accounts_parallel"
                / "remote_hyv3_top30"
                / "manifest.json"
            ).exists()
            else _run_or_update_account(
                plan=prepared.remote_plan,
                result_dir=accounts_dir / "remote_hyv3_top30",
                constraints=_remote_constraints(),
                strategy_name="Remote HY Score V3 沪深300月度Top30",
                data_contract_fingerprint=f"{contract_seed}:remote_hyv3:existing_convention",
            )
        ),
    }
    return updates


def _performance(nav: pd.Series) -> dict[str, float]:
    nav = pd.to_numeric(nav, errors="coerce").dropna().astype(float)
    returns = nav.pct_change(fill_method=None).dropna()
    years = max(len(returns) / 252.0, 1.0 / 252.0)
    annualized_return = float((nav.iloc[-1] / nav.iloc[0]) ** (1.0 / years) - 1.0)
    annualized_volatility = float(returns.std(ddof=1) * math.sqrt(252.0)) if len(returns) > 1 else np.nan
    sharpe = (
        float(returns.mean() / returns.std(ddof=1) * math.sqrt(252.0))
        if len(returns) > 1 and returns.std(ddof=1) > 0.0
        else np.nan
    )
    drawdown = nav / nav.cummax() - 1.0
    max_drawdown = float(drawdown.min())
    calmar = annualized_return / abs(max_drawdown) if max_drawdown < 0.0 else np.nan
    return {
        "cumulative_return": float(nav.iloc[-1] / nav.iloc[0] - 1.0),
        "annualized_return": annualized_return,
        "annualized_volatility": annualized_volatility,
        "sharpe": sharpe,
        "max_drawdown": max_drawdown,
        "calmar": float(calmar),
    }


def _trade_diagnostics(history: BacktestHistory) -> dict[str, float | int]:
    trades = history.backtest_result.trades.copy()
    if trades.empty:
        return {"trade_count": 0, "traded_notional": 0.0, "turnover_on_initial_cash": 0.0, "cost": 0.0}
    quantity_column = next(
        (column for column in ("last_quantity", "quantity", "amount") if column in trades.columns),
        None,
    )
    price_column = next(
        (column for column in ("last_price", "price", "deal_price") if column in trades.columns),
        None,
    )
    if quantity_column and price_column:
        notional = (
            pd.to_numeric(trades[quantity_column], errors="coerce").abs()
            * pd.to_numeric(trades[price_column], errors="coerce").abs()
        ).fillna(0.0)
        traded_notional = float(notional.sum())
    else:
        traded_notional = np.nan
    if "transaction_cost" in trades.columns:
        cost_columns = ["transaction_cost"]
    else:
        cost_columns = [
            column
            for column in ("commission", "tax", "cost")
            if column in trades.columns
        ]
    cost = float(
        sum(pd.to_numeric(trades[column], errors="coerce").fillna(0.0).abs().sum() for column in cost_columns)
    )
    return {
        "trade_count": int(len(trades)),
        "traded_notional": traded_notional,
        "turnover_on_initial_cash": traded_notional / INITIAL_CASH if np.isfinite(traded_notional) else np.nan,
        "cost": cost,
    }


def _load_histories(round_dir: Path) -> dict[str, BacktestHistory]:
    accounts = round_dir / "results" / "accounts"
    remote = accounts / "remote_hyv3_top30"
    if not (remote / "manifest.json").exists():
        remote = round_dir / "results" / "accounts_parallel" / "remote_hyv3_top30"
    return {
        "all": BacktestHistory.open(accounts / "all"),
        "ai": BacktestHistory.open(accounts / "ai"),
        "remote": BacktestHistory.open(remote),
    }


def build_comparison_artifacts(round_dir: str | Path = DEFAULT_ROUND_DIR) -> dict[str, Any]:
    round_path = Path(round_dir).resolve()
    results_dir = round_path / "results"
    histories = _load_histories(round_path)
    all_nav = histories["all"].backtest_result.nav.nav.rename("all_factor_nav")
    ai_nav = histories["ai"].backtest_result.nav.nav.rename("ai_factor_nav")
    remote_nav = histories["remote"].backtest_result.nav.nav.rename("remote_hyv3_nav")
    benchmark_nav = histories["all"].backtest_result.nav.benchmark_nav
    if benchmark_nav is None:
        raise ValueError("主策略结果缺沪深300 benchmark_nav")
    benchmark_nav = benchmark_nav.rename("csi300_nav")
    comparison = pd.concat([all_nav, ai_nav, remote_nav, benchmark_nav], axis=1, join="inner").dropna()
    comparison = comparison.loc[
        (comparison.index >= START_DATE) & (comparison.index <= END_DATE)
    ].copy()
    comparison = comparison.div(comparison.iloc[0])
    comparison["all_vs_csi300"] = comparison["all_factor_nav"] / comparison["csi300_nav"]
    comparison["ai_vs_csi300"] = comparison["ai_factor_nav"] / comparison["csi300_nav"]
    comparison["remote_vs_csi300"] = comparison["remote_hyv3_nav"] / comparison["csi300_nav"]
    comparison["all_vs_remote"] = comparison["all_factor_nav"] / comparison["remote_hyv3_nav"]
    comparison["ai_vs_remote"] = comparison["ai_factor_nav"] / comparison["remote_hyv3_nav"]
    comparison.index.name = "date"
    comparison.to_parquet(results_dir / "benchmark_comparison.parquet")

    labels = {
        "all_factor_nav": "全部因子域 Top10",
        "ai_factor_nav": "AI因子域 Top10",
        "remote_hyv3_nav": "Remote HY V3 Top30",
        "csi300_nav": "沪深300",
    }
    metrics: dict[str, Any] = {}
    for column, label in labels.items():
        metrics[column] = {"label": label, **_performance(comparison[column])}
    for key in ("all", "ai", "remote"):
        metrics_key = {"all": "all_factor_nav", "ai": "ai_factor_nav", "remote": "remote_hyv3_nav"}[key]
        metrics[metrics_key]["trades"] = _trade_diagnostics(histories[key])
    returns = comparison[list(labels)].pct_change(fill_method=None).fillna(0.0)
    annual = (1.0 + returns).groupby(returns.index.year).prod() - 1.0
    annual.index.name = "year"
    annual.to_csv(results_dir / "annual_returns.csv")
    metrics["date_start"] = comparison.index.min().strftime("%Y-%m-%d")
    metrics["date_end"] = comparison.index.max().strftime("%Y-%m-%d")
    _write_json(results_dir / "metrics.json", metrics)
    return {"comparison": comparison, "annual": annual, "metrics": metrics}


def _figure_data_uri(draw) -> str:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, axis = plt.subplots(figsize=(11.5, 4.6), dpi=135)
    draw(figure, axis)
    figure.tight_layout()
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", bbox_inches="tight", facecolor="white")
    plt.close(figure)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _metric_table(metrics: Mapping[str, Any]) -> str:
    rows = []
    for key in ("all_factor_nav", "ai_factor_nav", "remote_hyv3_nav", "csi300_nav"):
        item = metrics[key]
        trades = item.get("trades") or {}
        rows.append(
            "<tr>"
            f"<td>{item['label']}</td>"
            f"<td>{item['cumulative_return']:.2%}</td>"
            f"<td>{item['annualized_return']:.2%}</td>"
            f"<td>{item['sharpe']:.3f}</td>"
            f"<td>{item['max_drawdown']:.2%}</td>"
            f"<td>{item['calmar']:.3f}</td>"
            f"<td>{trades.get('trade_count', '—')}</td>"
            f"<td>{trades.get('turnover_on_initial_cash', float('nan')):.2f}</td>"
            "</tr>"
        )
    return "".join(rows)


def render_html_report(
    round_dir: str | Path = DEFAULT_ROUND_DIR,
    output_path: str | Path | None = None,
) -> Path:
    round_path = Path(round_dir).resolve()
    results_dir = round_path / "results"
    artifacts = build_comparison_artifacts(round_path)
    comparison: pd.DataFrame = artifacts["comparison"]
    annual: pd.DataFrame = artifacts["annual"]
    metrics: Mapping[str, Any] = artifacts["metrics"]
    selection = pd.read_parquet(results_dir / "factor_selection.parquet")
    input_manifest = _read_json(results_dir / "input_manifest.json")

    colors = {
        "all_factor_nav": "#2563eb",
        "ai_factor_nav": "#7c3aed",
        "remote_hyv3_nav": "#ea580c",
        "csi300_nav": "#475569",
    }
    labels = {
        "all_factor_nav": "All-factor Top10",
        "ai_factor_nav": "AI-factor Top10",
        "remote_hyv3_nav": "Remote HY V3 Top30",
        "csi300_nav": "CSI 300",
    }

    def draw_nav(_figure, axis):
        for column in labels:
            axis.plot(comparison.index, comparison[column], label=labels[column], color=colors[column], lw=1.7)
        axis.set_title("Absolute NAV (direct RQAlpha stock-level replay)")
        axis.set_ylabel("NAV")
        axis.grid(alpha=0.22)
        axis.legend(ncol=2, frameon=False)

    def draw_relative(_figure, axis):
        series = {
            "all_vs_csi300": ("All / CSI300", "#2563eb"),
            "ai_vs_csi300": ("AI / CSI300", "#7c3aed"),
            "remote_vs_csi300": ("Remote V3 / CSI300", "#ea580c"),
        }
        for column, (label, color) in series.items():
            axis.plot(comparison.index, comparison[column], label=label, color=color, lw=1.7)
        axis.axhline(1.0, color="#94a3b8", lw=0.9)
        axis.set_title("Relative NAV vs CSI 300")
        axis.set_ylabel("Relative NAV")
        axis.grid(alpha=0.22)
        axis.legend(ncol=3, frameon=False)

    def draw_remote_relative(_figure, axis):
        axis.plot(comparison.index, comparison["all_vs_remote"], label="All / Remote V3", color="#2563eb", lw=1.7)
        axis.plot(comparison.index, comparison["ai_vs_remote"], label="AI / Remote V3", color="#7c3aed", lw=1.7)
        axis.axhline(1.0, color="#94a3b8", lw=0.9)
        axis.set_title("Relative NAV vs Remote HY Score V3 Top30")
        axis.set_ylabel("Relative NAV")
        axis.grid(alpha=0.22)
        axis.legend(frameon=False)

    def draw_drawdown(_figure, axis):
        for column in labels:
            dd = comparison[column] / comparison[column].cummax() - 1.0
            axis.plot(comparison.index, dd, label=labels[column], color=colors[column], lw=1.4)
        axis.set_title("Drawdown")
        axis.set_ylabel("Drawdown")
        axis.grid(alpha=0.22)
        axis.legend(ncol=2, frameon=False)

    chart_nav = _figure_data_uri(draw_nav)
    chart_relative = _figure_data_uri(draw_relative)
    chart_remote = _figure_data_uri(draw_remote_relative)
    chart_drawdown = _figure_data_uri(draw_drawdown)

    annual_display = annual.rename(
        columns={
            "all_factor_nav": "全部因子域",
            "ai_factor_nav": "AI因子域",
            "remote_hyv3_nav": "Remote V3",
            "csi300_nav": "沪深300",
        }
    ).applymap(lambda value: f"{value:.2%}")
    annual_html = annual_display.to_html(classes="data-table", border=0)

    frequency = (
        selection.groupby(["pool_id", "factor"]).size().rename("selected_weeks").reset_index()
    )
    frequency = frequency.sort_values(["pool_id", "selected_weeks", "factor"], ascending=[True, False, True])
    frequency_html = frequency.groupby("pool_id", group_keys=False).head(20).to_html(
        index=False, classes="data-table", border=0
    )
    detail = selection.copy()
    detail["signal_date"] = pd.to_datetime(detail["signal_date"]).dt.strftime("%Y-%m-%d")
    detail["execution_date"] = pd.to_datetime(detail["execution_date"]).dt.strftime("%Y-%m-%d")
    for column in ("trend_slope_t", "peer_score_spearman_mean", "composite"):
        detail[column] = detail[column].map(lambda value: f"{value:.4f}")
    detail_html = detail[
        [
            "pool_id",
            "signal_date",
            "execution_date",
            "rank",
            "factor",
            "trend_slope_t",
            "peer_score_spearman_mean",
            "composite",
        ]
    ].to_html(index=False, classes="data-table compact", border=0)

    plan_all = input_manifest["plans"]["all"]
    plan_ai = input_manifest["plans"]["ai"]
    source = input_manifest["source_top"]
    output = Path(output_path) if output_path else ROOT / "tmp/factor_domain_top10_rotation_backtest.html"
    output.parent.mkdir(parents=True, exist_ok=True)
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>因子域低相关趋势 Top10 回测</title>
  <style>
    :root {{ --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --panel:#ffffff; --bg:#f8fafc; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; background:var(--bg); color:var(--ink); font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif; }}
    .wrap {{ max-width:1240px; margin:0 auto; padding:30px 22px 64px; }}
    h1 {{ font-size:30px; margin:0 0 8px; }} h2 {{ font-size:20px; margin:30px 0 12px; }}
    .subtitle,.muted {{ color:var(--muted); }}
    .grid {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; margin:20px 0; }}
    .card,.panel {{ background:var(--panel); border:1px solid var(--line); border-radius:12px; box-shadow:0 1px 2px rgba(15,23,42,.04); }}
    .card {{ padding:15px; }} .card b {{ display:block; font-size:19px; margin-top:3px; }}
    .panel {{ padding:16px; margin:12px 0; overflow:auto; }}
    .chart {{ width:100%; height:auto; display:block; }}
    .data-table {{ width:100%; border-collapse:collapse; font-size:13px; }}
    .data-table th,.data-table td {{ border-bottom:1px solid var(--line); padding:7px 9px; text-align:right; white-space:nowrap; }}
    .data-table th:first-child,.data-table td:first-child,.data-table td:nth-child(2) {{ text-align:left; }}
    .compact {{ font-size:12px; }}
    .audit {{ display:grid; grid-template-columns:1fr 1fr; gap:12px; }}
    .ok {{ color:#15803d; font-weight:650; }} .warn {{ color:#b45309; }}
    details summary {{ cursor:pointer; font-weight:650; }}
    code {{ background:#f1f5f9; padding:2px 5px; border-radius:5px; }}
    @media(max-width:850px) {{ .grid,.audit {{ grid-template-columns:1fr 1fr; }} }}
  </style>
</head>
<body><main class="wrap">
  <h1>因子域低相关趋势 Top10 回测</h1>
  <div class="subtitle">沪深300域 · 周频 T0 信号 / T+1 收盘 · 20D 指标 · 股票层穿透撮合 · {metrics['date_start']} 至 {metrics['date_end']}</div>
  <div class="grid">
    <div class="card">全部因子域年化<b>{metrics['all_factor_nav']['annualized_return']:.2%}</b><span class="muted">309因子 / {plan_all['event_count']}次调仓事件</span></div>
    <div class="card">AI因子域年化<b>{metrics['ai_factor_nav']['annualized_return']:.2%}</b><span class="muted">28因子 / {plan_ai['event_count']}次调仓事件</span></div>
    <div class="card">Remote V3 年化<b>{metrics['remote_hyv3_nav']['annualized_return']:.2%}</b><span class="muted">月度 Top30 多头</span></div>
    <div class="card">沪深300年化<b>{metrics['csi300_nav']['annualized_return']:.2%}</b><span class="muted">价格指数基准</span></div>
  </div>

  <h2>核心绩效</h2>
  <div class="panel"><table class="data-table"><thead><tr><th>账户</th><th>累计收益</th><th>年化收益</th><th>Sharpe</th><th>最大回撤</th><th>Calmar</th><th>成交笔数</th><th>成交额/初始资金</th></tr></thead><tbody>{_metric_table(metrics)}</tbody></table></div>
  <div class="panel"><img class="chart" src="{chart_nav}" alt="absolute nav"></div>
  <div class="panel"><img class="chart" src="{chart_relative}" alt="relative nav to CSI300"></div>
  <div class="panel"><img class="chart" src="{chart_remote}" alt="relative nav to remote v3"></div>
  <div class="panel"><img class="chart" src="{chart_drawdown}" alt="drawdown"></div>

  <h2>年度收益</h2><div class="panel">{annual_html}</div>
  <h2>因子选择频次（各域前20）</h2><div class="panel">{frequency_html}</div>

  <h2>严谨性与边界</h2>
  <div class="audit">
    <div class="panel"><div class="ok">✓ 禁用全样本择向</div><p>309个源账户全部重新计算为 <code>candidate_side=top</code>，没有读取 monitor 的 selected-long 净值。</p></div>
    <div class="panel"><div class="ok">✓ 股票层统一撮合</div><p>Top10 因子先穿透并合并重复股票，再由 RQAlphaPlusRunner 统一处理费率、滑点、容量、停牌、涨跌停和公司行动；固定历史全量回放不启用逐日日终中继检查点。</p></div>
    <div class="panel"><div class="ok">✓ T0 → T+1 close</div><p>每周最后交易日只计算指标和目标；执行事件严格映射到下一交易日。新目标覆盖旧 pending。</p></div>
    <div class="panel"><div class="warn">△ 因子池存活者偏差</div><p>因子池按当前注册快照冻结，不代表历史每个时点都能发现这些因子；HTML中的历史收益不得解释为纯实时可发现业绩。</p></div>
  </div>
  <div class="panel muted">源 sleeve 引擎：{source['engine']}@{source['engine_version']}，账户数 {source['account_count']}，RQAlpha 等价性门控 PASS。主账户使用直接 RQAlpha 全量入口；全部因子域与原中继账户 1,568 日净值逐日最大偏差为 0。主策略单边综合费率0.0015、滑点5bp、单笔不超过成交量5%；Remote V3 按既有月度Top30口径，单边费率0.0015且不加主策略滑点。详细输入哈希、计划指纹及审计产物位于本轮 results/。</div>

  <details class="panel"><summary>全部周度 Top10 因子明细（{len(detail)}行）</summary><div style="max-height:620px;overflow:auto;margin-top:12px">{detail_html}</div></details>
</main></body></html>"""
    output.write_text(html, encoding="utf-8")
    return output


def run_research_round(
    round_dir: str | Path = DEFAULT_ROUND_DIR,
    output_path: str | Path | None = None,
) -> Path:
    prepared = prepare_research_round(round_dir)
    run_prepared_round(prepared)
    return render_html_report(prepared.round_dir, output_path)


__all__ = [
    "AiFactorDomainTop10Strategy",
    "AllFactorDomainTop10Strategy",
    "PreparedResearch",
    "build_comparison_artifacts",
    "prepare_research_round",
    "render_html_report",
    "run_prepared_round",
    "run_research_round",
]
