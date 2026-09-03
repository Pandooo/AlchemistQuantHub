#!/usr/bin/env python3
"""US ABCM r2 formal 月度/周度回测驱动。

只在项目进程内覆盖 RQAlpha 的数据与美股 instrument 语义：

* FMP OHLCV matrix 由 ``RQAlphaPlusRunner.run`` 现有参数注入；
* 普通股代码保持 FMP 原样，整股交易 ``round_lot=1``；
* 关闭 A 股账户 T+1 限制，但信号仍由 ``entry_lag=1`` 在下一交易日收盘执行；
* 每个 RQAlpha 子进程只执行一个 group 任务，并写可恢复的独立完成 marker；
* 退市执行使用 FMP 当前静态 ``delistedDate`` 与完整 OHLCV 合法 bar
  的显式前视 oracle；有日期时取 ``latest legal <= D-10``，缺日期时
  才使用未右删失的 global last-legal；
* 股票撮合价保持 split-adjusted，现金分红按 ``adjDividend`` 税前入账且不自动再投资；
* 正式 benchmark 仅为 ``^IXIC`` 与 ``SOXX proxy``，SOXX 使用 dividend-adjusted close，
  两分支复用同一组 20 个 group marker；
* 正式 ``all`` run 顺序执行 monthly/weekly，任一时刻最多 5 个业务 worker。

本文件不修改 quant_core，也不训练或改写任何 checkpoint/formal 产物。
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import multiprocessing
import os
import re
import sys
import traceback
import uuid
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from factor.panyue.us_abcm_research.cloud_deploy.us_execution import (
    MAX_EXACT_SHARES,
    exact_share_quantity,
    integer_share_delta,
    legal_ohlcv,
)
from quant_core.strategy import StrategyBase

RESEARCH_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = Path(__file__).resolve().parents[4]
SPEC_PATH = RESEARCH_DIR / "SPEC.md"
US_EXECUTION_PATH = Path(__file__).resolve().with_name("us_execution.py")

FACTOR_CODE = "US_ABCM_RGRU_COMBINED"
FACTOR_NAME = "ABCM式GRU深度学习合成因子(美股)"
FACTOR_VERSION = "0.2.0-r2-r3-server-aligned"
BACKTEST_VARIANT = "NON_PIT_ORACLE_10D_LAST_LEGAL_GROSS_DIVIDEND"
ORACLE_LEAD_SESSIONS = 10
GROUP_TASK_CONTRACT_VERSION = (
    "us_abcm_r2_backtest_v14_non_pit_oracle_10d_last_legal_gross_dividend"
)
OUTPUT_CONTRACT_VERSION = (
    "us_abcm_r2_backtest_v15_non_pit_oracle_10d_last_legal_gross_dividend"
)
US_EXECUTION_POLICY_VERSION = (
    "us_abcm_execution_policy_v8_non_pit_oracle_10d_last_legal_gross_dividend"
)
POSITION_LIFECYCLE_AUDIT_VERSION = "us_abcm_position_lifecycle_audit_v4"
TRADE_EVENT_AUDIT_VERSION = "us_abcm_trade_event_audit_v1"
DIVIDEND_AUDIT_VERSION = "us_abcm_dividend_audit_v1"

START_DATE = "2020-01-01"
END_DATE = "2026-07-08"
EXPECTED_FIRST_DATE = "2020-01-02"
EXPECTED_FORMAL_SHAPE = (1636, 7655)
EXPECTED_FORMAL_SHA256 = (
    "3c7c2ed5cbd5ace56954a41cfde113f1fb4c95c9072a938e8b529131027bf4d3"
)
SINGLE_SIDE_COST = 0.0015
ROUND_LOT = 1
MAX_ALLOWED_WORKERS = 5
EXPECTED_GROUP_TASKS = 20

FMP_CALENDAR = "fmp_us_all_market_trading_calendar_1d_is_open"
FMP_BENCHMARK_CLOSE = (
    "fmp_global_benchmark_dividend_adjusted_eod_1d_close"
)
FMP_DIVIDEND_EVENT = "fmp_us_acs_dividend_event"
# SPEC 0.3.38: 原 fmp_us_acs_info_static_delisted_date 已退役 (与本名重复的事实源,
# 两者在 1,182 只交集上零分歧, 本名覆盖 5,375 只 vs 1,194 只)。旧名是 (symbol, date)
# 长表, 本名是 (1 x 23,054) 宽表快照, 故加载后需 _delisted_wide_to_long 转形。
FMP_STATIC_DELISTED_DATE = "fmp_us_security_static_delisted_date"
FMP_EXECUTION_POLICY_FIELDS = (FMP_STATIC_DELISTED_DATE,)
# 仅保留给既有纯函数回归测试；当前 preflight 不再读取这三张 PIT matrix。
FMP_LIFECYCLE_EXIT = "fmp_us_acs_lifecycle_1d_exit_signal"
FMP_LIFECYCLE_NON_PRIMARY = "fmp_us_acs_lifecycle_1d_non_primary"
FMP_SECURITY_NON_COMMON = "fmp_us_acs_security_1d_non_common"
BENCHMARK_SPECS: tuple[dict[str, str], ...] = (
    {
        "slug": "nasdaq_composite",
        "symbol": "^IXIC",
        "role": "index",
        "label": "NASDAQ Composite",
    },
    {
        "slug": "soxx_proxy",
        "symbol": "SOXX",
        "role": "etf_proxy",
        "label": "PHLX Semiconductor/SOX proxy (SOXX ETF)",
    },
)
FMP_STOCK_FIELDS: dict[str, str | None] = {
    "open": "fmp_us_acs_eod_1d_open",
    "high": "fmp_us_acs_eod_1d_high",
    "low": "fmp_us_acs_eod_1d_low",
    "close": "fmp_us_acs_eod_1d_close",
    "volume": "fmp_us_acs_eod_1d_volume",
    "total_turnover": None,
    "prev_close": None,
    "adj_factor": None,
}
DISABLED_INDEX_FIELDS: dict[str, None] = {
    "open": None,
    "high": None,
    "low": None,
    "close": None,
    "volume": None,
    "total_turnover": None,
    "prev_close": None,
    "adj_factor": None,
}
DISABLED_LISTED_DATE = {"matrix_name": None, "encoding": "iso"}

REQUIRED_PARQUETS = (
    "processed_score.parquet",
    "summary.parquet",
    "summary_by_year.parquet",
    "group_nav.parquet",
    "long_nav.parquet",
    "long_short_returns.parquet",
    "start_offset_long_nav.parquet",
    "ic_series.parquet",
    "cumulative_ic.parquet",
    "coverage.parquet",
    "drawdown.parquet",
    "barra_correlation.parquet",
    "barra_regression.parquet",
    "autocorrelation.parquet",
    "group_summary.parquet",
    "long_method_summary.parquet",
    "period_labels.parquet",
    "coverage_series.parquet",
)
REQUIRED_JSON = (
    "params.json",
    "warnings.json",
    "runtime_inputs.json",
    "preprocess_lineage.json",
    "leakage_audit.json",
    "factor_quick_check.json",
    "backtest_row.json",
    "run_identity.json",
)
REQUIRED_CHARTS = (
    "long_nav.png",
    "short_nav.png",
    "long_short_nav.png",
    "funnel.png",
    "annual_table_actual.png",
    "annual_table_diff.png",
    "annual_heatmap.png",
    "cumulative_ic.png",
    "groups_nav.png",
    "factor_distribution.png",
    "autocorrelation.png",
)
BENCHMARK_INDEPENDENT_PARQUETS = (
    "processed_score.parquet",
    "group_nav.parquet",
    "ic_series.parquet",
    "cumulative_ic.parquet",
    "coverage.parquet",
    "coverage_series.parquet",
    "group_summary.parquet",
    "autocorrelation.parquet",
)
TASK_ARTIFACT_FILENAMES = (
    "nav.parquet",
    "portfolio.parquet",
    "trades.parquet",
    "positions.parquet",
    "execution_events.parquet",
    "consumed_dividend_events.parquet",
    "dividend_receivables.parquet",
    "execution_audit.json",
    "position_lifecycle_audit.json",
    "dividend_audit.json",
)
DIVIDEND_EVENT_COLUMNS = (
    "order_book_id",
    "announcement_date",
    "ex_dividend_date",
    "book_closure_date",
    "payable_date",
    "dividend_cash_before_tax",
    "round_lot",
)
DIVIDEND_CONSUMED_COLUMNS = (
    *DIVIDEND_EVENT_COLUMNS,
    "entitlement_shares",
    "expected_cash",
    "payment_within_run",
)

_ALLOWED_SYMBOLS: frozenset[str] = frozenset()
_US_EXECUTION_POLICY: dict[str, Any] = {}
_US_EXECUTION_POLICY_SHA256 = ""
_US_DIVIDEND_MATRIX_SHA256 = ""
_US_DIVIDEND_CONSUMER_SHA256 = ""
_US_DIVIDEND_CONSUMER_ROWS = -1
_LAST_US_RUN_ARTIFACTS: dict[str, Any] | None = None


class UsExecutionInvariantError(RuntimeError):
    """US 项目执行门禁被破坏，必须跨 RQAlpha callback 边界失败。"""


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _execution_helper_sha256() -> str:
    """绑定整数股 sizing/合法 bar 判定实现，防止旧 marker 跨代码复用。"""

    digest = _sha256_file(US_EXECUTION_PATH)
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise RuntimeError("US execution helper SHA 非法")
    return digest


def _sha256_storage_path(path: Path) -> str:
    """对 matrix 单文件或目录式 store 生成确定性内容 SHA。"""
    if path.is_file():
        return _sha256_file(path)
    if not path.is_dir():
        raise FileNotFoundError(f"matrix storage 不存在: {path}")
    digest = hashlib.sha256()
    files = sorted(item for item in path.rglob("*") if item.is_file())
    if not files:
        raise FileNotFoundError(f"matrix storage 目录为空: {path}")
    for item in files:
        relative = item.relative_to(path).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "little"))
        digest.update(relative)
        digest.update(bytes.fromhex(_sha256_file(item)))
    return digest.hexdigest()


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")


def _identity_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value)).hexdigest()


def _frame_values_sha256(frame: pd.DataFrame) -> str:
    values = frame.to_numpy(dtype="float64", copy=True)
    if not np.isfinite(values).all():
        raise ValueError("frame values SHA 仅接受全 finite 面板")
    digest = hashlib.sha256()
    digest.update(_axis_sha256(pd.Index(frame.index)).encode("ascii"))
    digest.update(_axis_sha256(pd.Index(frame.columns)).encode("ascii"))
    digest.update(np.ascontiguousarray(values).tobytes())
    return digest.hexdigest()


def _dataframe_content_sha256(frame: pd.DataFrame) -> str:
    """与 parquet 物理 metadata 无关的 DataFrame 内容身份。"""
    digest = hashlib.sha256()
    digest.update(_canonical_json([str(value) for value in frame.columns]))
    digest.update(_canonical_json([str(dtype) for dtype in frame.dtypes]))
    hashed = pd.util.hash_pandas_object(
        frame,
        index=True,
        categorize=True,
    ).to_numpy(dtype="uint64", copy=False)
    digest.update(np.ascontiguousarray(hashed).tobytes())
    return digest.hexdigest()


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        number = float(value)
        return number if np.isfinite(number) else None
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if value is pd.NA:
        return None
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def _atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp-{os.getpid()}-{uuid.uuid4().hex}"
    raw = json.dumps(
        _json_safe(payload),
        ensure_ascii=False,
        allow_nan=False,
        indent=2,
        sort_keys=True,
        default=str,
    ).encode("utf-8")
    with tmp.open("wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def _atomic_parquet(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.stem}.tmp-{os.getpid()}-{uuid.uuid4().hex}.parquet"
    frame.to_parquet(tmp)
    os.replace(tmp, path)


def _append_progress(run_dir: Path, payload: dict[str, Any]) -> None:
    event = {"timestamp_utc": _utc_now(), **payload}
    run_dir.mkdir(parents=True, exist_ok=True)
    with (run_dir / "progress.jsonl").open("ab") as stream:
        stream.write(_canonical_json(_json_safe(event)) + b"\n")
        stream.flush()


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON 根对象必须是 dict: {path}")
    return value


def _read_standard_output_json(path: Path, *, name: str) -> Any:
    value = json.loads(path.read_text(encoding="utf-8"))
    expected_type = list if name == "warnings.json" else dict
    if not isinstance(value, expected_type):
        raise ValueError(
            f"{name} JSON 根对象必须是 {expected_type.__name__}: {path}"
        )
    return value


def _axis_sha256(values: pd.Index) -> str:
    digest = hashlib.sha256()
    for value in values:
        raw = str(value).encode("utf-8")
        digest.update(len(raw).to_bytes(8, "little"))
        digest.update(raw)
    return digest.hexdigest()


def validate_formal(
    formal_path: Path,
    meta_path: Path,
    *,
    expected_sha256: str = EXPECTED_FORMAL_SHA256,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """校验正式 formal 的不可变身份与轴，不做任何修复。"""

    if not formal_path.is_file():
        raise FileNotFoundError(f"formal 不存在: {formal_path}")
    if not meta_path.is_file():
        raise FileNotFoundError(f"formal meta 不存在: {meta_path}")
    actual_sha = _sha256_file(formal_path)
    if actual_sha != expected_sha256:
        raise ValueError(
            f"formal SHA 漂移: actual={actual_sha} expected={expected_sha256}"
        )
    meta = _read_json(meta_path)
    if not meta:
        raise ValueError(f"formal meta 为空: {meta_path}")
    expected_meta = {
        "schema_version": 2,
        "variant": "us_abcm_r2_r3_aligned",
        "path": "weekly",
        "aggregation": "exact five-seed arithmetic mean",
        "start": EXPECTED_FIRST_DATE,
        "end": END_DATE,
        "model_years": list(range(2020, 2027)),
    }
    for key, expected in expected_meta.items():
        if meta.get(key) != expected:
            raise ValueError(
                f"formal meta {key} 漂移: {meta.get(key)!r} != {expected!r}"
            )
    if meta.get("formal_sha256") != actual_sha:
        raise ValueError("formal meta formal_sha256 与文件不一致")
    seeds = meta.get("seeds")
    if not isinstance(seeds, list) or len(seeds) != 5 or len(set(seeds)) != 5:
        raise ValueError(f"formal meta seeds 非 exact 5 seed: {seeds!r}")

    score = pd.read_parquet(formal_path)
    if not isinstance(score, pd.DataFrame):
        raise TypeError("formal 必须是 DataFrame")
    if score.shape != EXPECTED_FORMAL_SHAPE:
        raise ValueError(
            f"formal shape={score.shape} != {EXPECTED_FORMAL_SHAPE}"
        )
    if isinstance(score.index, pd.MultiIndex):
        raise ValueError("formal index 不得为 MultiIndex")
    dates = pd.DatetimeIndex(pd.to_datetime(score.index, errors="raise"))
    if dates.tz is not None:
        raise ValueError("formal 日期轴不得带时区")
    if dates.hasnans or dates.has_duplicates or not dates.is_monotonic_increasing:
        raise ValueError("formal 日期轴含 NaT、重复或非单调")
    if not dates.equals(dates.normalize()):
        raise ValueError("formal 日期轴必须为自然日")
    if dates[0].strftime("%Y-%m-%d") != EXPECTED_FIRST_DATE:
        raise ValueError(f"formal 起点漂移: {dates[0]}")
    if dates[-1].strftime("%Y-%m-%d") != END_DATE:
        raise ValueError(f"formal 终点漂移: {dates[-1]}")

    symbols = pd.Index([str(value) for value in score.columns], dtype="object")
    if isinstance(score.columns, pd.MultiIndex) or symbols.has_duplicates:
        raise ValueError("formal symbol 轴非法或有重复")
    if any(not symbol.strip() for symbol in symbols):
        raise ValueError("formal symbol 轴含空代码")
    score = score.copy(deep=False)
    score.index = dates
    score.columns = symbols
    numeric = score.to_numpy(dtype=np.float64, copy=False)
    if np.isinf(numeric).any():
        raise ValueError("formal 含正负无穷")
    finite_per_day = np.isfinite(numeric).sum(axis=1)
    if int(finite_per_day.min()) < 30:
        raise ValueError(
            f"formal 最小有效截面={int(finite_per_day.min())} < 30"
        )

    identity = {
        "path": str(formal_path.resolve()),
        "sha256": actual_sha,
        "meta_path": str(meta_path.resolve()),
        "meta_sha256": _sha256_file(meta_path),
        "shape": [int(score.shape[0]), int(score.shape[1])],
        "date_start": dates[0].strftime("%Y-%m-%d"),
        "date_end": dates[-1].strftime("%Y-%m-%d"),
        "date_axis_sha256": _axis_sha256(dates.strftime("%Y-%m-%d")),
        "symbol_axis_sha256": _axis_sha256(symbols),
        "finite_values": int(np.isfinite(numeric).sum()),
        "min_finite_cross_section": int(finite_per_day.min()),
    }
    return score, identity


def _read_matrix_metadata(
    inspect: dict[str, Any],
    *,
    include_storage_sha: bool = False,
) -> dict[str, Any]:
    md_raw = inspect.get("md_path")
    if not md_raw:
        raise FileNotFoundError(
            f"matrix {inspect.get('matrix_name')} 缺同名 .md 元数据"
        )
    md_path = Path(str(md_raw))
    text = md_path.read_text(encoding="utf-8")
    for heading in ("## 1.", "## 2.", "## 3.", "## 4."):
        if heading not in text:
            raise ValueError(f"matrix 元数据缺四节标题 {heading}: {md_path}")
    identity = {
        **_json_safe(inspect),
        "md_sha256": _sha256_file(md_path),
    }
    if include_storage_sha:
        storage_path = Path(str(inspect.get("parquet_path", "")))
        identity["storage_sha256"] = _sha256_storage_path(storage_path)
    return identity


def _numeric_frame_content_sha256(frame: pd.DataFrame) -> str:
    """对允许 NaN 的数值面板生成与 parquet metadata 无关的内容身份。"""

    numeric = frame.astype("float64", copy=False)
    return _dataframe_content_sha256(numeric)


def _normalize_binary_policy_matrix(
    frame: pd.DataFrame,
    *,
    name: str,
    dates: pd.DatetimeIndex,
    symbols: pd.Index,
) -> pd.DataFrame:
    out = _validated_binary_policy_frame(frame, name=name, symbols=symbols)
    return out.reindex(index=dates, columns=symbols).astype("float32")


def _validated_binary_policy_frame(
    frame: pd.DataFrame,
    *,
    name: str,
    symbols: pd.Index,
) -> pd.DataFrame:
    if isinstance(frame.index, pd.MultiIndex):
        raise ValueError(f"{name} 消费视图不得残留 MultiIndex")
    out = frame.copy(deep=False)
    out.index = pd.DatetimeIndex(pd.to_datetime(out.index, errors="raise")).normalize()
    out.columns = pd.Index([str(value) for value in out.columns], dtype="object")
    if out.index.has_duplicates or not out.index.is_monotonic_increasing:
        raise ValueError(f"{name} 日期轴重复或非单调")
    if out.columns.has_duplicates:
        raise ValueError(f"{name} symbol 轴重复")
    out = out.reindex(columns=symbols).astype("float32")
    values = out.to_numpy(dtype="float32", copy=False)
    finite = np.isfinite(values)
    if not np.isin(values[finite], np.array([1.0], dtype="float32")).all():
        raise ValueError(f"{name} 只允许 1/NaN")
    return out


def _first_active_policy_dates(frame: pd.DataFrame) -> dict[str, str]:
    values = np.isfinite(frame.to_numpy(dtype="float32", copy=False))
    any_active = values.any(axis=0)
    if not any_active.any():
        return {}
    first = values[:, any_active].argmax(axis=0)
    active_symbols = frame.columns[any_active]
    return {
        str(symbol): frame.index[int(position)].strftime("%Y-%m-%d")
        for symbol, position in zip(active_symbols, first, strict=True)
    }


def _compile_execution_policy(
    *,
    calendar_dates: pd.DatetimeIndex,
    symbols: pd.Index,
    exit_signal: pd.DataFrame,
    non_primary: pd.DataFrame,
    non_common: pd.DataFrame,
    last_legal_bar_by_symbol: dict[str, str | None],
) -> dict[str, Any]:
    """把三张 PIT matrix 编译成 worker 可一次装载的紧凑执行策略。"""

    dates = pd.DatetimeIndex(calendar_dates).normalize()
    if dates.empty or dates.has_duplicates or not dates.is_monotonic_increasing:
        raise ValueError("execution policy 官方 calendar 非法")
    symbol_axis = pd.Index(
        [
            _canonical_order_book_id(value, name="execution_policy.symbol")
            for value in symbols
        ],
        dtype="object",
    )
    if symbol_axis.has_duplicates:
        raise ValueError("execution policy canonical symbol 轴重复")
    normalized_last_legal = {
        str(symbol): (
            None
            if date_text is None
            else pd.Timestamp(date_text).normalize().strftime("%Y-%m-%d")
        )
        for symbol, date_text in last_legal_bar_by_symbol.items()
    }
    if set(normalized_last_legal) != set(symbol_axis):
        missing = sorted(set(symbol_axis) - set(normalized_last_legal))
        extra = sorted(set(normalized_last_legal) - set(symbol_axis))
        raise ValueError(
            "execution policy last_legal_bar symbol 轴不一致: "
            f"missing={missing[:20]} extra={extra[:20]}"
        )
    valid_calendar = set(dates.strftime("%Y-%m-%d"))
    invalid_last_legal = {
        symbol: date_text
        for symbol, date_text in normalized_last_legal.items()
        if date_text is not None and date_text not in valid_calendar
    }
    if invalid_last_legal:
        raise ValueError(
            "execution policy last_legal_bar 含非官方 session: "
            f"{dict(list(sorted(invalid_last_legal.items()))[:20])}"
        )
    original_non_common = _validated_binary_policy_frame(
        non_common,
        name=FMP_SECURITY_NON_COMMON,
        symbols=symbol_axis,
    )
    frames = {
        "exit_signal": _normalize_binary_policy_matrix(
            exit_signal,
            name=FMP_LIFECYCLE_EXIT,
            dates=dates,
            symbols=symbol_axis,
        ),
        "non_primary": _normalize_binary_policy_matrix(
            non_primary,
            name=FMP_LIFECYCLE_NON_PRIMARY,
            dates=dates,
            symbols=symbol_axis,
        ),
        "non_common": _normalize_binary_policy_matrix(
            non_common,
            name=FMP_SECURITY_NON_COMMON,
            dates=dates,
            symbols=symbol_axis,
        ),
    }

    exit_values = frames["exit_signal"].to_numpy(dtype="float32", copy=False)
    exit_rows, exit_columns = np.where(np.isfinite(exit_values))
    exit_records = pd.DataFrame(
        {
            "date": dates.take(exit_rows).strftime("%Y-%m-%d"),
            "symbol": symbol_axis.take(exit_columns).astype(str),
            "reason": "pit_primary_listing_exit",
        }
    )

    non_primary_from = _first_active_policy_dates(frames["non_primary"])
    non_common_from = _first_active_policy_dates(original_non_common)

    # 非普通证券的官方分类是新的 PIT 信息；若在回测期内首次出现，仍按
    # 固定 T+1 在下一 session 退出。回测起点已经为 1 的证券仅作为买入硬门。
    non_common_exit_records: list[dict[str, str]] = []
    first_session = dates[0]
    for symbol, ann_text in sorted(non_common_from.items()):
        ann = pd.Timestamp(ann_text)
        if ann <= first_session:
            continue
        next_position = int(dates.searchsorted(ann, side="right"))
        if next_position < len(dates):
            non_common_exit_records.append(
                {
                    "date": dates[next_position].strftime("%Y-%m-%d"),
                    "symbol": symbol,
                    "reason": "pit_non_common_security_exit",
                }
            )
    if non_common_exit_records:
        exit_records = pd.concat(
            [exit_records, pd.DataFrame(non_common_exit_records)],
            ignore_index=True,
        )
    if not exit_records.empty:
        exit_records = (
            exit_records.drop_duplicates(["date", "symbol", "reason"])
            .sort_values(["date", "symbol", "reason"], kind="mergesort")
            .reset_index(drop=True)
        )

    exit_by_date: dict[str, list[dict[str, str]]] = {}
    if not exit_records.empty:
        exit_by_date = {
            str(date): group[["symbol", "reason"]].to_dict("records")
            for date, group in exit_records.groupby("date", sort=True)
        }
    for date_text, records in exit_by_date.items():
        for record in records:
            hard_date = non_primary_from.get(record["symbol"])
            if hard_date is not None and date_text >= hard_date:
                raise ValueError(
                    "PIT 退出命令不得晚于/等于 non-primary 生效日: "
                    f"symbol={record['symbol']} exit={date_text} effective={hard_date}"
                )

    blocked_from: dict[str, str] = {}
    for date_text, records in sorted(exit_by_date.items()):
        for record in records:
            blocked_from.setdefault(str(record["symbol"]), str(date_text))
    for source in (non_primary_from, non_common_from):
        for symbol, date_text in source.items():
            current = blocked_from.get(symbol)
            if current is None or date_text < current:
                blocked_from[symbol] = date_text

    payload = {
        "version": US_EXECUTION_POLICY_VERSION,
        "backtest_variant": BACKTEST_VARIANT,
        "non_pit": True,
        "oracle_lead_sessions": ORACLE_LEAD_SESSIONS,
        "compiler_mode": "legacy_matrix_test_fixture",
        "oracle_last_legal_enabled": True,
        "last_legal_right_censor_date": dates[-1].strftime("%Y-%m-%d"),
        "oracle_source_matrix": FMP_STATIC_DELISTED_DATE,
        "calendar_start": dates[0].strftime("%Y-%m-%d"),
        "calendar_end": dates[-1].strftime("%Y-%m-%d"),
        "calendar_sha256": _axis_sha256(dates.strftime("%Y-%m-%d")),
        "symbol_axis_sha256": _axis_sha256(symbol_axis),
        "exit_by_date": exit_by_date,
        "non_primary_from": dict(sorted(non_primary_from.items())),
        "non_common_from": dict(sorted(non_common_from.items())),
        "blocked_from": dict(sorted(blocked_from.items())),
        "last_legal_bar_by_symbol": dict(sorted(normalized_last_legal.items())),
        "matrix_consumer_sha256": {
            name: _numeric_frame_content_sha256(frame)
            for name, frame in frames.items()
        },
        "counts": {
            "exit_commands": int(len(exit_records)),
            "non_primary_symbols": int(len(non_primary_from)),
            "non_common_symbols": int(len(non_common_from)),
            "blocked_symbols": int(len(blocked_from)),
            "symbols_with_legal_bar": int(
                sum(value is not None for value in normalized_last_legal.values())
            ),
        },
    }
    return {**payload, "identity_sha256": _identity_sha256(payload)}


def _delisted_wide_to_long(frame: pd.DataFrame) -> pd.DataFrame:
    """(1 x N) 宽表退市日快照 → (symbol, date) 长表, 兼容下游既有长表消费口径。

    fmp_us_security_static_delisted_date 是宽表静态快照 (末行为当前值); 本函数把它
    摊成旧 fmp_us_acs_info_static_delisted_date 的形状, 使消费逻辑无需改动。
    退市日缺失者保留为 NaT —— 下游用 reindex(symbol_axis) 对齐, 缺失即"未退市"。
    """
    if frame.empty:
        raise ValueError(f"{FMP_STATIC_DELISTED_DATE} 静态快照为空")
    latest = frame.iloc[-1]
    return pd.DataFrame(
        {
            "symbol": [str(sym) for sym in latest.index],
            "date": pd.to_datetime(latest.to_numpy(), errors="coerce"),
        }
    )


def _compile_non_pit_oracle_execution_policy(
    *,
    calendar_dates: pd.DatetimeIndex,
    run_dates: pd.DatetimeIndex,
    symbols: pd.Index,
    static_delisted_dates: pd.DataFrame,
    legal_execution: pd.DataFrame,
) -> dict[str, Any]:
    """把 FMP 静态退市日编译为显式前视执行策略。

    共享 matrix 仅保留 provider ``delistedDate``；提前 10 个 session
    与完整 OHLCV 合法 bar 历史的双重前视假设只在本项目 driver 内编译。
    """

    dates = pd.DatetimeIndex(calendar_dates).normalize()
    if dates.empty or dates.has_duplicates or not dates.is_monotonic_increasing:
        raise ValueError("NON_PIT oracle 官方 calendar 非法")
    replay_dates = pd.DatetimeIndex(run_dates).normalize()
    if (
        replay_dates.empty
        or replay_dates.has_duplicates
        or not replay_dates.is_monotonic_increasing
    ):
        raise ValueError("NON_PIT oracle 回测 session 轴非法")
    if len(replay_dates.difference(dates)):
        raise ValueError("NON_PIT oracle 回测轴含非官方 session")

    symbol_axis = pd.Index(
        [
            _canonical_order_book_id(value, name="execution_policy.symbol")
            for value in symbols
        ],
        dtype="object",
    )
    if symbol_axis.has_duplicates:
        raise ValueError("NON_PIT oracle canonical symbol 轴重复")

    legal_frame = legal_execution.copy(deep=False)
    if isinstance(legal_frame.index, pd.MultiIndex):
        raise ValueError("NON_PIT oracle legal_execution 不得残留 MultiIndex")
    legal_frame.index = pd.DatetimeIndex(
        pd.to_datetime(legal_frame.index, errors="raise")
    ).normalize()
    legal_frame.columns = pd.Index(
        [
            _canonical_order_book_id(
                value, name="execution_policy.legal_execution.symbol"
            )
            for value in legal_frame.columns
        ],
        dtype="object",
    )
    if legal_frame.index.has_duplicates or legal_frame.columns.has_duplicates:
        raise ValueError("NON_PIT oracle legal_execution 轴重复")
    if not legal_frame.index.equals(replay_dates):
        raise ValueError("NON_PIT oracle legal_execution 日期轴不一致")
    if not legal_frame.columns.equals(symbol_axis):
        raise ValueError("NON_PIT oracle legal_execution symbol 轴不一致")
    legal_values = legal_frame.to_numpy(copy=False)
    if legal_values.dtype != np.dtype("bool"):
        raise ValueError("NON_PIT oracle legal_execution 必须是严格 bool 面板")
    legal_values = np.ascontiguousarray(legal_values, dtype=bool)
    legal_execution_sha256 = _dataframe_content_sha256(
        legal_frame.astype("uint8", copy=False)
    )

    required_columns = {"symbol", "date"}
    missing_columns = sorted(required_columns - set(static_delisted_dates.columns))
    if missing_columns:
        raise ValueError(
            f"{FMP_STATIC_DELISTED_DATE} 缺列: {missing_columns}"
        )
    source = static_delisted_dates.loc[:, ["symbol", "date"]].copy()
    source["symbol"] = source["symbol"].map(
        lambda value: _canonical_order_book_id(
            value, name=f"{FMP_STATIC_DELISTED_DATE}.symbol"
        )
    )
    if source["symbol"].duplicated().any():
        raise ValueError(f"{FMP_STATIC_DELISTED_DATE} symbol 重复")
    missing_symbols = sorted(set(symbol_axis) - set(source["symbol"]))
    if missing_symbols:
        raise ValueError(
            f"{FMP_STATIC_DELISTED_DATE} 缺 formal symbol: {missing_symbols[:20]}"
        )
    raw_dates = source["date"]
    source["date"] = pd.to_datetime(
        raw_dates, errors="coerce", format="mixed"
    ).dt.normalize()
    if (raw_dates.notna() & source["date"].isna()).any():
        raise ValueError(f"{FMP_STATIC_DELISTED_DATE} 含无效日期")
    source = source.set_index("symbol").reindex(symbol_axis)

    normalized_last_legal: dict[str, str | None] = {}
    for column_position, symbol in enumerate(symbol_axis):
        legal_rows = np.flatnonzero(legal_values[:, column_position])
        normalized_last_legal[str(symbol)] = (
            None
            if legal_rows.size == 0
            else replay_dates[int(legal_rows[-1])].strftime("%Y-%m-%d")
        )

    run_start = replay_dates[0]
    run_end = replay_dates[-1]
    session_values = dates.to_numpy(dtype="datetime64[ns]")
    exit_by_date: dict[str, list[dict[str, str]]] = {}
    non_primary_from: dict[str, str] = {}
    oracle_source_dates: dict[str, str] = {}
    insufficient_history: list[dict[str, str]] = []
    missing_prelead_legal: list[dict[str, str]] = []
    carry_in_symbols: list[str] = []
    global_last_legal_after_lead_symbols: list[str] = []

    for symbol_position, (symbol, delisted_date) in enumerate(
        source["date"].items()
    ):
        symbol_text = str(symbol)
        last_legal_text = normalized_last_legal[symbol_text]
        last_legal = (
            None
            if last_legal_text is None
            else pd.Timestamp(last_legal_text).normalize()
        )
        last_legal_censored = last_legal is not None and last_legal >= run_end
        uncensored_last_legal = (
            last_legal is not None and not last_legal_censored
        )

        delisted: pd.Timestamp | None = None
        scheduled_execution: pd.Timestamp | None = None
        if not pd.isna(delisted_date):
            delisted = pd.Timestamp(delisted_date).normalize()
            if delisted > dates[-1]:
                raise ValueError(
                    "NON_PIT oracle 官方 calendar 水位不足: "
                    f"symbol={symbol_text} delisted_date="
                    f"{delisted.strftime('%Y-%m-%d')} calendar_end="
                    f"{dates[-1].strftime('%Y-%m-%d')}"
                )
            oracle_source_dates[symbol_text] = delisted.strftime("%Y-%m-%d")
            effective_position = int(
                np.searchsorted(
                    session_values,
                    delisted.to_datetime64(),
                    side="left",
                )
            )
            if effective_position < len(dates):
                non_primary_from[symbol_text] = dates[
                    effective_position
                ].strftime("%Y-%m-%d")

            if effective_position < ORACLE_LEAD_SESSIONS:
                if delisted >= run_start:
                    insufficient_history.append(
                        {
                            "symbol": symbol_text,
                            "delisted_date": delisted.strftime("%Y-%m-%d"),
                        }
                    )
                continue
            scheduled_execution = dates[
                effective_position - ORACLE_LEAD_SESSIONS
            ]

        if delisted is not None and delisted <= run_start:
            # non_primary_from 已足以在回测首日阻断历史已退市 ticker。
            continue

        scoped_last_legal: pd.Timestamp | None = None
        if scheduled_execution is not None:
            if scheduled_execution > run_end:
                # 名义 D-10 尚未到达，不得用截断回放尾部猜测提前退出。
                continue
            if scheduled_execution < run_start:
                # 回测从现金开始；历史已进入退出窗口的 ticker 首日只做禁入。
                resolved_execution = scheduled_execution
                resolution_reason = "lead_10d"
            else:
                cutoff = int(
                    replay_dates.searchsorted(scheduled_execution, side="right")
                )
                legal_rows = np.flatnonzero(
                    legal_values[:cutoff, symbol_position]
                )
                if legal_rows.size == 0:
                    missing_prelead_legal.append(
                        {
                            "symbol": symbol_text,
                            "provider_delisted_date": delisted.strftime(
                                "%Y-%m-%d"
                            ),
                            "scheduled_execution_date": scheduled_execution.strftime(
                                "%Y-%m-%d"
                            ),
                        }
                    )
                    resolved_execution = scheduled_execution
                    resolution_reason = "no_prelead_legal_block"
                else:
                    scoped_last_legal = replay_dates[int(legal_rows[-1])]
                    resolved_execution = scoped_last_legal
                    resolution_reason = (
                        "lead_10d"
                        if scoped_last_legal == scheduled_execution
                        else "last_legal_cap"
                    )
                if last_legal is not None and last_legal > scheduled_execution:
                    global_last_legal_after_lead_symbols.append(symbol_text)
        elif uncensored_last_legal and last_legal is not None:
            resolved_execution = last_legal
            resolution_reason = "last_legal_fallback"
        else:
            continue

        execution_position = int(dates.get_loc(resolved_execution))
        signal_date = (
            dates[execution_position - 1]
            if execution_position > 0
            else pd.NaT
        )
        if resolved_execution < run_start:
            policy_date = run_start
            reason = "non_pit_oracle_carry_in_block"
            carry_in_symbols.append(symbol_text)
        elif resolved_execution <= run_end:
            policy_date = resolved_execution
            reason = {
                "lead_10d": "non_pit_oracle_10d_delisted_date_exit",
                "last_legal_cap": "non_pit_oracle_10d_last_legal_cap_exit",
                "last_legal_fallback": "non_pit_oracle_last_legal_fallback_exit",
                "no_prelead_legal_block": (
                    "non_pit_oracle_10d_no_prelead_legal_block"
                ),
            }[resolution_reason]
        else:
            continue
        date_text = policy_date.strftime("%Y-%m-%d")
        exit_by_date.setdefault(date_text, []).append(
            {
                "symbol": symbol_text,
                "reason": reason,
                "resolution_reason": resolution_reason,
                "signal_date": (
                    None
                    if pd.isna(signal_date)
                    else signal_date.strftime("%Y-%m-%d")
                ),
                "policy_date": date_text,
                "scheduled_execution_date": (
                    None
                    if scheduled_execution is None
                    else scheduled_execution.strftime("%Y-%m-%d")
                ),
                "resolved_execution_date": resolved_execution.strftime(
                    "%Y-%m-%d"
                ),
                "provider_delisted_date": (
                    None
                    if delisted is None
                    else delisted.strftime("%Y-%m-%d")
                ),
                "last_legal_scope_end": (
                    None
                    if scheduled_execution is None
                    else scheduled_execution.strftime("%Y-%m-%d")
                ),
                "observed_prelead_legal_bar": (
                    None
                    if scoped_last_legal is None
                    else scoped_last_legal.strftime("%Y-%m-%d")
                ),
                "observed_last_legal_bar": last_legal_text,
                "last_legal_bar_censored": bool(last_legal_censored),
                "block_only": reason
                in {
                    "non_pit_oracle_carry_in_block",
                    "non_pit_oracle_10d_no_prelead_legal_block",
                },
            }
        )

    if insufficient_history:
        raise ValueError(
            "NON_PIT oracle 对回测期退市标的缺少 10-session 历史: "
            f"{insufficient_history[:20]}"
        )
    exit_by_date = {
        date_text: sorted(records, key=lambda item: str(item["symbol"]))
        for date_text, records in sorted(exit_by_date.items())
    }

    blocked_from: dict[str, str] = {}
    for date_text, records in exit_by_date.items():
        for record in records:
            blocked_from.setdefault(str(record["symbol"]), date_text)
    for symbol, date_text in non_primary_from.items():
        current = blocked_from.get(symbol)
        if current is None or date_text < current:
            blocked_from[symbol] = date_text

    payload = {
        "version": US_EXECUTION_POLICY_VERSION,
        "backtest_variant": BACKTEST_VARIANT,
        "non_pit": True,
        "oracle_lead_sessions": ORACLE_LEAD_SESSIONS,
        "compiler_mode": "non_pit_oracle_10d_last_legal_lte_lead_block",
        "oracle_last_legal_enabled": True,
        "legal_execution_sha256": legal_execution_sha256,
        "legal_execution_resolution": (
            "latest_legal_at_or_before_lead_or_permanent_block"
        ),
        "last_legal_right_censor_date": run_end.strftime("%Y-%m-%d"),
        "oracle_source_matrix": FMP_STATIC_DELISTED_DATE,
        "calendar_start": dates[0].strftime("%Y-%m-%d"),
        "calendar_end": dates[-1].strftime("%Y-%m-%d"),
        "calendar_sha256": _axis_sha256(dates.strftime("%Y-%m-%d")),
        "symbol_axis_sha256": _axis_sha256(symbol_axis),
        "exit_by_date": exit_by_date,
        "non_primary_from": dict(sorted(non_primary_from.items())),
        "non_common_from": {},
        "blocked_from": dict(sorted(blocked_from.items())),
        "last_legal_bar_by_symbol": dict(sorted(normalized_last_legal.items())),
        "oracle_source_date_by_symbol": dict(sorted(oracle_source_dates.items())),
        "matrix_consumer_sha256": {
            FMP_STATIC_DELISTED_DATE: _identity_sha256(
                dict(sorted(oracle_source_dates.items()))
            )
        },
        "counts": {
            "exit_commands": int(sum(map(len, exit_by_date.values()))),
            "carry_in_exit_commands": int(len(carry_in_symbols)),
            "lead_10d_exit_commands": int(
                sum(
                    record["resolution_reason"] == "lead_10d"
                    for records in exit_by_date.values()
                    for record in records
                )
            ),
            "last_legal_cap_exit_commands": int(
                sum(
                    record["resolution_reason"] == "last_legal_cap"
                    for records in exit_by_date.values()
                    for record in records
                )
            ),
            "last_legal_fallback_exit_commands": int(
                sum(
                    record["resolution_reason"] == "last_legal_fallback"
                    for records in exit_by_date.values()
                    for record in records
                )
            ),
            "no_prelead_legal_block_commands": int(
                len(missing_prelead_legal)
            ),
            "block_only_commands": int(
                sum(
                    bool(record["block_only"])
                    for records in exit_by_date.values()
                    for record in records
                )
            ),
            "global_last_legal_after_lead_symbols": int(
                len(set(global_last_legal_after_lead_symbols))
            ),
            "provider_delisted_symbols": int(len(oracle_source_dates)),
            "missing_provider_delisted_symbols": int(
                len(symbol_axis) - len(oracle_source_dates)
            ),
            "non_primary_symbols": int(len(non_primary_from)),
            "non_common_symbols": 0,
            "blocked_symbols": int(len(blocked_from)),
            "symbols_with_legal_bar": int(
                sum(value is not None for value in normalized_last_legal.values())
            ),
            "right_censored_last_legal_symbols": int(
                sum(value == run_end.strftime("%Y-%m-%d") for value in normalized_last_legal.values())
            ),
            "missing_last_legal_symbols": int(
                sum(value is None for value in normalized_last_legal.values())
            ),
        },
    }
    return {**payload, "identity_sha256": _identity_sha256(payload)}


def _dividend_events_sha256(events: pd.DataFrame) -> str:
    normalized = events.loc[:, DIVIDEND_EVENT_COLUMNS].copy()
    for column in (
        "announcement_date",
        "ex_dividend_date",
        "book_closure_date",
        "payable_date",
    ):
        normalized[column] = normalized[column].map(
            lambda value: None
            if pd.isna(value)
            else pd.Timestamp(value).strftime("%Y-%m-%d")
        )
    records = normalized.to_dict("records")
    return hashlib.sha256(_canonical_json(records)).hexdigest()


def _validated_dividend_events(
    events: pd.DataFrame,
    *,
    calendar_dates: pd.DatetimeIndex,
) -> pd.DataFrame:
    """规范化并独立复验 RQAlpha 分红事件长表。"""

    if not isinstance(events, pd.DataFrame) or events.empty:
        raise ValueError("FMP dividend event matrix 为空")
    missing = sorted(set(DIVIDEND_EVENT_COLUMNS) - set(events.columns))
    if missing:
        raise ValueError(f"FMP dividend event matrix 缺字段: {missing}")
    frame = events.loc[:, DIVIDEND_EVENT_COLUMNS].copy()
    source_symbols = frame["order_book_id"].astype("string")
    canonical_symbols = source_symbols.str.strip().str.upper()
    if canonical_symbols.isna().any() or canonical_symbols.eq("").any():
        raise ValueError("FMP dividend event matrix 含空 order_book_id")
    if not source_symbols.equals(canonical_symbols):
        raise ValueError("FMP dividend event matrix order_book_id 非 canonical 大写形式")
    frame["order_book_id"] = canonical_symbols
    for column in (
        "announcement_date",
        "ex_dividend_date",
        "book_closure_date",
        "payable_date",
    ):
        source = frame[column]
        nonblank = source.notna() & source.astype("string").str.strip().ne("")
        parsed = pd.to_datetime(source.where(nonblank), errors="coerce").dt.normalize()
        required = column != "announcement_date"
        if parsed.loc[nonblank].isna().any() or (required and parsed.isna().any()):
            raise ValueError(f"FMP dividend event {column} 含无效日期")
        frame[column] = parsed
    frame["dividend_cash_before_tax"] = pd.to_numeric(
        frame["dividend_cash_before_tax"], errors="coerce"
    )
    frame["round_lot"] = pd.to_numeric(frame["round_lot"], errors="coerce")
    cash = frame["dividend_cash_before_tax"].to_numpy(dtype=float)
    if not np.isfinite(cash).all() or (cash <= 0.0).any():
        raise ValueError("FMP dividend event 现金额必须为有限正数")
    if not frame["round_lot"].eq(ROUND_LOT).all():
        raise ValueError("FMP dividend event round_lot 必须恒为1")

    calendar = pd.DatetimeIndex(calendar_dates).normalize()
    if calendar.empty or calendar.has_duplicates or not calendar.is_monotonic_increasing:
        raise ValueError("FMP dividend event 复验收到非法官方 calendar")
    calendar_values = calendar.to_numpy(dtype="datetime64[ns]")
    ex_values = frame["ex_dividend_date"].to_numpy(dtype="datetime64[ns]")
    ex_positions = np.searchsorted(calendar_values, ex_values, side="left")
    exact_ex = (ex_positions < len(calendar_values)) & (
        calendar_values[np.minimum(ex_positions, len(calendar_values) - 1)]
        == ex_values
    )
    if not exact_ex.all() or (ex_positions == 0).any():
        raise ValueError("FMP dividend event ex-date 非官方 session 或缺前序 session")
    expected_book = calendar.take(ex_positions - 1).to_numpy(dtype="datetime64[ns]")
    if not np.array_equal(
        frame["book_closure_date"].to_numpy(dtype="datetime64[ns]"),
        expected_book,
    ):
        raise ValueError("FMP dividend event book_closure_date 不是 ex-date 前一官方 session")
    for column in ("book_closure_date", "payable_date"):
        if len(pd.DatetimeIndex(frame[column]).difference(calendar)):
            raise ValueError(f"FMP dividend event {column} 含非官方 session")
    if (frame["payable_date"] < frame["ex_dividend_date"]).any():
        raise ValueError("FMP dividend event payable_date 早于 ex-date")
    announced_late = frame["announcement_date"].notna() & (
        frame["announcement_date"] > frame["ex_dividend_date"]
    )
    if announced_late.any():
        raise ValueError("FMP dividend event announcement_date 晚于 ex-date")
    if frame.duplicated(["order_book_id", "book_closure_date"]).any():
        raise ValueError("FMP dividend event (symbol,book_closure_date) 重复")

    frame = frame.sort_values(
        ["order_book_id", "ex_dividend_date"], kind="mergesort"
    ).reset_index(drop=True)
    for symbol, group in frame.groupby("order_book_id", sort=False):
        if len(group) < 2:
            continue
        prior_payable = group["payable_date"].iloc[:-1].to_numpy(
            dtype="datetime64[ns]"
        )
        next_ex = group["ex_dividend_date"].iloc[1:].to_numpy(
            dtype="datetime64[ns]"
        )
        if (next_ex <= prior_payable).any():
            raise ValueError(
                "FMP dividend event 存在 RQAlpha 单应收槽重叠: "
                f"symbol={symbol}"
            )
    frame["round_lot"] = frame["round_lot"].astype("int64")
    return frame


def preflight_matrices(
    matrix_root: Path,
    score: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any], dict[str, Any]]:
    """验证 US 交易面板与两条外部 benchmark 的正式消费轴。"""

    from quant_core.matrix import MatrixAdapter

    adapter = MatrixAdapter(matrix_root)
    identities: dict[str, Any] = {}
    stock_matrix_names = tuple(
        str(name) for name in FMP_STOCK_FIELDS.values() if name is not None
    )
    required = (FMP_CALENDAR, *stock_matrix_names, *FMP_EXECUTION_POLICY_FIELDS)
    for name in required:
        identities[name] = _read_matrix_metadata(
            adapter.inspect(name, warn_stale=False),
            include_storage_sha=name in FMP_EXECUTION_POLICY_FIELDS,
        )
    identities[FMP_BENCHMARK_CLOSE] = _read_matrix_metadata(
        adapter.inspect(FMP_BENCHMARK_CLOSE, warn_stale=False),
        include_storage_sha=True,
    )
    identities[FMP_DIVIDEND_EVENT] = _read_matrix_metadata(
        adapter.inspect(FMP_DIVIDEND_EVENT, warn_stale=False),
        include_storage_sha=True,
    )

    calendar = adapter.get_matrix(
        FMP_CALENDAR,
        warn_stale=False,
    )
    if calendar.empty:
        raise ValueError("US 官方交易日历为空")
    calendar_dates = pd.DatetimeIndex(pd.to_datetime(calendar.index)).normalize()
    if calendar_dates.has_duplicates or not calendar_dates.is_monotonic_increasing:
        raise ValueError("US 官方交易日历重复或非单调")

    off_calendar = score.index.difference(calendar_dates)
    if len(off_calendar):
        raise ValueError(f"formal 含非官方 US session: count={len(off_calendar)}")

    dividend_events = _validated_dividend_events(
        adapter.get_matrix(FMP_DIVIDEND_EVENT, warn_stale=False),
        calendar_dates=calendar_dates,
    )
    consumer_events = dividend_events.loc[
        dividend_events["order_book_id"].isin(score.columns)
        & dividend_events["ex_dividend_date"].between(
            pd.Timestamp(START_DATE), pd.Timestamp(END_DATE)
        )
    ].copy()
    if consumer_events.empty:
        raise ValueError(
            "正式 universe/窗口内无任何 dividend consumer event，拒绝退化为纯价格回测"
        )
    identities["dividend_consumer_view"] = {
        "matrix_name": FMP_DIVIDEND_EVENT,
        "accounting": "gross_cash_adjDividend_no_reinvestment",
        "split_event": "off",
        "all_rows": int(len(dividend_events)),
        "all_symbols": int(dividend_events["order_book_id"].nunique()),
        "all_values_sha256": _dividend_events_sha256(dividend_events),
        "consumer_rows": int(len(consumer_events)),
        "consumer_symbols": int(consumer_events["order_book_id"].nunique()),
        "consumer_values_sha256": _dividend_events_sha256(consumer_events),
        "consumer_ex_start": (
            consumer_events["ex_dividend_date"].min().strftime("%Y-%m-%d")
            if not consumer_events.empty
            else None
        ),
        "consumer_ex_end": (
            consumer_events["ex_dividend_date"].max().strftime("%Y-%m-%d")
            if not consumer_events.empty
            else None
        ),
        "round_lot": ROUND_LOT,
        "overlap_gate": "PASS",
    }

    stock_panels: dict[str, pd.DataFrame] = {}
    for field in ("open", "high", "low", "close", "volume"):
        matrix_name = str(FMP_STOCK_FIELDS[field])
        panel = adapter.get_matrix(
            matrix_name,
            T=END_DATE,
            start=START_DATE,
            end=END_DATE,
            columns=list(score.columns),
            warn_stale=False,
        )
        panel.index = pd.DatetimeIndex(
            pd.to_datetime(panel.index, errors="raise")
        ).normalize()
        panel.columns = pd.Index(
            [str(value) for value in panel.columns],
            dtype="object",
        )
        if panel.index.has_duplicates or not panel.index.is_monotonic_increasing:
            raise ValueError(f"{matrix_name} 日期轴重复或非单调")
        if panel.columns.has_duplicates:
            raise ValueError(f"{matrix_name} symbol 轴重复")
        if field == "close":
            engine_dates = panel.dropna(how="all").index
            if not engine_dates.equals(score.index):
                missing_engine = score.index.difference(engine_dates)
                extra_engine = engine_dates.difference(score.index)
                raise ValueError(
                    "RQAlpha close calendar 与 formal/官方 session 轴不一致: "
                    f"missing={len(missing_engine)} extra={len(extra_engine)}"
                )
        missing_dates = score.index.difference(panel.index)
        missing_symbols = score.columns.difference(panel.columns)
        if len(missing_dates) or len(missing_symbols):
            raise ValueError(
                f"formal/{matrix_name} 轴不一致: "
                f"missing_dates={len(missing_dates)} "
                f"missing_symbols={len(missing_symbols)}"
            )
        panel = panel.reindex(index=score.index, columns=score.columns).astype(float)
        values = panel.to_numpy(dtype=np.float64, copy=False)
        if np.isinf(values).any():
            raise ValueError(f"{matrix_name} 含正负无穷")
        stock_panels[field] = panel

    close = stock_panels["close"]
    close_values = close.to_numpy(dtype=np.float64, copy=False)
    score_values = score.to_numpy(dtype=np.float64, copy=False)
    score_finite = np.isfinite(score_values)
    close_finite = np.isfinite(close_values) & (close_values > 0.0)
    score_without_close = score_finite & ~close_finite
    eligible_per_day = (score_finite & close_finite).sum(axis=1)
    if int(eligible_per_day.min()) < 30:
        raise ValueError(
            "formal 与 close 交集的最小有效截面不足: "
            f"{int(eligible_per_day.min())} < 30"
        )
    identities["calendar_gate"] = {
        "rows": int(len(calendar_dates)),
        "date_start": calendar_dates[0].strftime("%Y-%m-%d"),
        "date_end": calendar_dates[-1].strftime("%Y-%m-%d"),
        "date_axis_sha256": _axis_sha256(calendar_dates.strftime("%Y-%m-%d")),
    }
    identities["close_consumer_view"] = {
        "shape": [int(close.shape[0]), int(close.shape[1])],
        "date_axis_sha256": _axis_sha256(close.index.strftime("%Y-%m-%d")),
        "symbol_axis_sha256": _axis_sha256(close.columns),
        "finite_values": int(np.isfinite(close_values).sum()),
        "score_finite_close_missing": int(score_without_close.sum()),
        "min_eligible_cross_section": int(eligible_per_day.min()),
        "eligibility_policy": "finite(score) & finite(close)",
    }

    open_values = stock_panels["open"].to_numpy(dtype=np.float64, copy=False)
    high_values = stock_panels["high"].to_numpy(dtype=np.float64, copy=False)
    low_values = stock_panels["low"].to_numpy(dtype=np.float64, copy=False)
    volume_values = stock_panels["volume"].to_numpy(dtype=np.float64, copy=False)
    legal_execution = (
        np.isfinite(open_values)
        & np.isfinite(high_values)
        & np.isfinite(low_values)
        & close_finite
        & np.isfinite(volume_values)
        & (open_values > 0.0)
        & (high_values > 0.0)
        & (low_values > 0.0)
        & (volume_values > 0.0)
        & (high_values >= np.maximum.reduce([open_values, low_values, close_values]))
        & (low_values <= np.minimum(open_values, close_values))
    )
    legal_per_day = legal_execution.sum(axis=1)
    if int(legal_per_day.min()) < 1:
        raise ValueError("FMP OHLCV 至少一个正式 session 无任何合法成交 bar")
    identities["ohlcv_consumer_view"] = {
        "shape": [int(close.shape[0]), int(close.shape[1])],
        "date_axis_sha256": _axis_sha256(close.index.strftime("%Y-%m-%d")),
        "symbol_axis_sha256": _axis_sha256(close.columns),
        "field_content_sha256": {
            field: _numeric_frame_content_sha256(panel)
            for field, panel in stock_panels.items()
        },
        "legal_stock_days": int(legal_execution.sum()),
        "min_legal_cross_section": int(legal_per_day.min()),
        "execution_bar_gate": (
            "finite positive OHLCV & high>=max(open,low,close) "
            "& low<=min(open,close) & volume>0"
        ),
        "minimum_trade_volume": 1,
    }

    static_delisted_dates = _delisted_wide_to_long(
        adapter.get_matrix(FMP_STATIC_DELISTED_DATE, warn_stale=False)
    )
    execution_policy = _compile_non_pit_oracle_execution_policy(
        calendar_dates=calendar_dates,
        run_dates=score.index,
        symbols=score.columns,
        static_delisted_dates=static_delisted_dates,
        legal_execution=pd.DataFrame(
            legal_execution,
            index=score.index,
            columns=score.columns,
            dtype=bool,
        ),
    )
    identities["execution_policy"] = execution_policy

    benchmark = adapter.get_matrix(
        FMP_BENCHMARK_CLOSE,
        T=END_DATE,
        start=START_DATE,
        end=END_DATE,
        warn_stale=False,
    )
    if benchmark.empty:
        raise ValueError("FMP 全球 benchmark close matrix 为空")
    benchmark.index = pd.DatetimeIndex(
        pd.to_datetime(benchmark.index, errors="raise")
    ).normalize()
    benchmark.columns = pd.Index(
        [str(value) for value in benchmark.columns],
        dtype="object",
    )
    if benchmark.index.has_duplicates or not benchmark.index.is_monotonic_increasing:
        raise ValueError("FMP benchmark provider date 轴重复或非单调")
    required_benchmarks = [spec["symbol"] for spec in BENCHMARK_SPECS]
    missing_benchmarks = sorted(set(required_benchmarks) - set(benchmark.columns))
    if missing_benchmarks:
        raise ValueError(f"FMP benchmark matrix 缺列: {missing_benchmarks}")
    missing_benchmark_dates = score.index.difference(benchmark.index)
    if len(missing_benchmark_dates):
        raise ValueError(
            "FMP benchmark matrix 缺正式 US session: "
            f"count={len(missing_benchmark_dates)} "
            f"sample={missing_benchmark_dates[:20].astype(str).tolist()}"
        )
    benchmark = benchmark.loc[:, required_benchmarks].reindex(score.index).astype(float)
    benchmark_values = benchmark.to_numpy(dtype=np.float64, copy=False)
    if not np.isfinite(benchmark_values).all():
        missing_by_symbol = {
            symbol: int((~np.isfinite(benchmark[symbol].to_numpy(dtype=float))).sum())
            for symbol in required_benchmarks
        }
        raise ValueError(
            "FMP benchmark 正式 US session 含缺值，禁止依赖内部 ffill: "
            f"{missing_by_symbol}"
        )
    benchmark_views: dict[str, Any] = {}
    for spec in BENCHMARK_SPECS:
        symbol = spec["symbol"]
        view = benchmark[[symbol]]
        benchmark_views[symbol] = {
            "slug": spec["slug"],
            "role": spec["role"],
            "label": spec["label"],
            "rows": int(len(view)),
            "date_start": view.index[0].strftime("%Y-%m-%d"),
            "date_end": view.index[-1].strftime("%Y-%m-%d"),
            "date_axis_sha256": _axis_sha256(view.index.strftime("%Y-%m-%d")),
            "values_sha256": _frame_values_sha256(view),
            "finite_values": int(np.isfinite(view.to_numpy()).sum()),
        }
    identities["benchmark_consumer_view"] = {
        "matrix_name": FMP_BENCHMARK_CLOSE,
        "shape": [int(benchmark.shape[0]), int(benchmark.shape[1])],
        "columns": required_benchmarks,
        "values_sha256": _frame_values_sha256(benchmark),
        "no_fill_gate": "PASS",
        "views": benchmark_views,
    }
    return close, benchmark, identities, execution_policy


def postprocess_formal(score: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """执行 Factor 声明的 MAD→rank，并证明评价层 rank 精确幂等。"""

    from quant_core.factor import MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK
    from quant_core.factor.post_process import apply_post_processing

    values = np.full(score.shape, np.nan, dtype=np.float64)
    steps = (MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK)
    for pos, (_, row) in enumerate(score.iterrows()):
        result = apply_post_processing(row, steps, {})["final"]
        values[pos] = result.reindex(score.columns).to_numpy(dtype=np.float64)
    processed = pd.DataFrame(values, index=score.index, columns=score.columns)
    reranked = processed.rank(axis=1, pct=True)
    left = processed.to_numpy(dtype=np.float64, copy=False)
    right = reranked.to_numpy(dtype=np.float64, copy=False)
    if not np.array_equal(left, right, equal_nan=True):
        delta = np.abs(left - right)
        max_delta = float(np.nanmax(delta)) if np.isfinite(delta).any() else None
        raise ValueError(
            "Factor 后处理后的 rank_pct 非精确幂等，拒绝继续: "
            f"max_delta={max_delta}"
        )
    return processed, {
        "factor_stage": [
            {"name": MAD_WINSORIZE_3SIGMA.name, "method": MAD_WINSORIZE_3SIGMA.method},
            {"name": STANDARDIZE_RANK.name, "method": STANDARDIZE_RANK.method},
        ],
        "backtest_stage": [
            {
                "name": "rank_pct",
                "execution": "preprocessed_score",
                "reason": "Factor terminal rank; second rank proved exact-idempotent",
            }
        ],
        "duplicate_check": "PASS",
        "duplicates": [],
        "idempotence": {
            "method": "rank_pct",
            "exact_equal_nan": True,
            "rows_checked": int(processed.shape[0]),
        },
    }


def _identity_symbol(value: Any) -> str:
    return str(value).strip().upper()


def _identity_symbols(values: Any) -> list[str] | None:
    if values is None:
        return None
    return [_identity_symbol(value) for value in values]


def _us_is_valid_stock(value: Any) -> bool:
    symbol = _identity_symbol(value)
    return bool(symbol) and symbol in _ALLOWED_SYMBOLS


def _validated_execution_policy(policy: dict[str, Any]) -> dict[str, Any]:
    if policy.get("version") != US_EXECUTION_POLICY_VERSION:
        raise ValueError("US execution policy version 漂移")
    if policy.get("backtest_variant") != BACKTEST_VARIANT:
        raise ValueError("US execution policy NON_PIT oracle 变体漂移")
    if policy.get("non_pit") is not True:
        raise ValueError("US execution policy 必须显式标记 non_pit=true")
    if int(policy.get("oracle_lead_sessions", -1)) != ORACLE_LEAD_SESSIONS:
        raise ValueError("US execution policy oracle_lead_sessions 漂移")
    if policy.get("oracle_last_legal_enabled") is not True:
        raise ValueError("US execution policy 必须启用 last-legal oracle")
    right_censor_date = str(policy.get("last_legal_right_censor_date", ""))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", right_censor_date):
        raise ValueError("US execution policy last-legal 右删失日期非法")
    if policy.get("oracle_source_matrix") != FMP_STATIC_DELISTED_DATE:
        raise ValueError("US execution policy oracle source matrix 漂移")
    identity = str(policy.get("identity_sha256", ""))
    if not re.fullmatch(r"[0-9a-f]{64}", identity):
        raise ValueError("US execution policy identity_sha256 非法")
    payload = {key: value for key, value in policy.items() if key != "identity_sha256"}
    if _identity_sha256(payload) != identity:
        raise ValueError("US execution policy 内容 SHA 漂移")
    for key in (
        "exit_by_date",
        "non_primary_from",
        "non_common_from",
        "blocked_from",
        "last_legal_bar_by_symbol",
    ):
        if not isinstance(policy.get(key), dict):
            raise ValueError(f"US execution policy 缺字典字段: {key}")
    for symbol, date_text in policy["last_legal_bar_by_symbol"].items():
        if not str(symbol).strip():
            raise ValueError("US execution policy last_legal_bar symbol 为空")
        if date_text is not None and not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}", str(date_text)
        ):
            raise ValueError("US execution policy last_legal_bar 日期非法")
    compiler_mode = str(policy.get("compiler_mode", ""))
    if compiler_mode not in {
        "legacy_matrix_test_fixture",
        "non_pit_oracle_10d_last_legal_lte_lead_block",
    }:
        raise ValueError("US execution policy compiler_mode 非法")
    if compiler_mode != "legacy_matrix_test_fixture":
        legal_execution_sha256 = str(
            policy.get("legal_execution_sha256", "")
        )
        if not re.fullmatch(r"[0-9a-f]{64}", legal_execution_sha256):
            raise ValueError("US execution policy legal_execution_sha256 非法")
        if policy.get("legal_execution_resolution") != (
            "latest_legal_at_or_before_lead_or_permanent_block"
        ):
            raise ValueError("US execution policy legal_execution resolution 漂移")
    recomputed_blocked: dict[str, str] = {}
    for date_text, records in sorted(policy["exit_by_date"].items()):
        for record in records:
            if compiler_mode == "legacy_matrix_test_fixture":
                recomputed_blocked.setdefault(
                    str(record["symbol"]), str(date_text)
                )
                continue
            policy_date = str(record.get("policy_date", ""))
            resolved_date = str(record.get("resolved_execution_date", ""))
            scheduled_date = record.get("scheduled_execution_date")
            provider_date = record.get("provider_delisted_date")
            scope_end = record.get("last_legal_scope_end")
            observed_prelead = record.get("observed_prelead_legal_bar")
            observed_last_legal = record.get("observed_last_legal_bar")
            resolution_reason = str(record.get("resolution_reason", ""))
            if policy_date != str(date_text):
                raise ValueError("US execution policy record policy_date 漂移")
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", resolved_date):
                raise ValueError("US execution policy resolved_execution_date 非法")
            if resolution_reason not in {
                "lead_10d",
                "last_legal_cap",
                "last_legal_fallback",
                "no_prelead_legal_block",
            }:
                raise ValueError("US execution policy resolution_reason 非法")
            carry_in = str(record.get("reason")) == "non_pit_oracle_carry_in_block"
            block_only = record.get("block_only")
            expected_block_only = carry_in or (
                resolution_reason == "no_prelead_legal_block"
            )
            if block_only is not expected_block_only:
                raise ValueError("US execution policy block_only 语义漂移")
            if carry_in:
                if not resolved_date < policy_date:
                    raise ValueError("US execution policy carry-in 日期非法")
            elif resolved_date != policy_date:
                raise ValueError("US execution policy 执行日与 policy key 漂移")
            if resolution_reason == "lead_10d":
                if (
                    scheduled_date != resolved_date
                    or provider_date is None
                    or scope_end != scheduled_date
                    or (not carry_in and observed_prelead != resolved_date)
                    or (carry_in and observed_prelead is not None)
                ):
                    raise ValueError("US execution policy lead-10d 解析漂移")
            elif resolution_reason == "last_legal_cap":
                if (
                    provider_date is None
                    or scheduled_date is None
                    or scope_end != scheduled_date
                    or observed_prelead != resolved_date
                    or not resolved_date < str(scheduled_date)
                    or observed_last_legal is None
                    or str(observed_last_legal) < resolved_date
                ):
                    raise ValueError("US execution policy last-legal cap 解析漂移")
            elif resolution_reason == "last_legal_fallback":
                if (
                    provider_date is not None
                    or scheduled_date is not None
                    or scope_end is not None
                    or observed_prelead is not None
                    or observed_last_legal != resolved_date
                    or record.get("last_legal_bar_censored") is not False
                ):
                    raise ValueError(
                        "US execution policy last-legal fallback 解析漂移"
                    )
            else:
                if (
                    carry_in
                    or provider_date is None
                    or scheduled_date != resolved_date
                    or scope_end != scheduled_date
                    or observed_prelead is not None
                ):
                    raise ValueError(
                        "US execution policy no-prelead block 解析漂移"
                    )
            recomputed_blocked.setdefault(str(record["symbol"]), str(date_text))
    for key in ("non_primary_from", "non_common_from"):
        for symbol, date_text in policy[key].items():
            current = recomputed_blocked.get(str(symbol))
            if current is None or str(date_text) < current:
                recomputed_blocked[str(symbol)] = str(date_text)
    if dict(sorted(recomputed_blocked.items())) != policy["blocked_from"]:
        raise ValueError("US execution policy blocked_from 独立复算漂移")
    return policy


def _load_worker_execution_policy() -> None:
    global _US_DIVIDEND_CONSUMER_ROWS, _US_DIVIDEND_CONSUMER_SHA256
    global _US_DIVIDEND_MATRIX_SHA256
    global _US_EXECUTION_POLICY, _US_EXECUTION_POLICY_SHA256

    path_raw = os.environ.get("US_ABCM_EXECUTION_POLICY_PATH")
    expected_sha = os.environ.get("US_ABCM_EXECUTION_POLICY_SHA256", "")
    if not path_raw or not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
        raise RuntimeError("worker 缺 US execution policy 路径/SHA")
    path = Path(path_raw)
    if not path.is_file():
        raise FileNotFoundError(f"US execution policy 不存在: {path}")
    policy = _validated_execution_policy(_read_json(path))
    if policy["identity_sha256"] != expected_sha:
        raise RuntimeError("worker US execution policy 与期望 SHA 不一致")
    dividend_sha = os.environ.get("US_ABCM_DIVIDEND_MATRIX_SHA256", "")
    if not re.fullmatch(r"[0-9a-f]{64}", dividend_sha):
        raise RuntimeError("worker 缺合法 dividend matrix SHA")
    consumer_sha = os.environ.get("US_ABCM_DIVIDEND_CONSUMER_SHA256", "")
    consumer_rows_raw = os.environ.get("US_ABCM_DIVIDEND_CONSUMER_ROWS", "")
    if not re.fullmatch(r"[0-9a-f]{64}", consumer_sha):
        raise RuntimeError("worker 缺合法 dividend consumer SHA")
    try:
        consumer_rows = int(consumer_rows_raw)
    except ValueError as exc:
        raise RuntimeError("worker dividend consumer rows 非法") from exc
    if consumer_rows < 0:
        raise RuntimeError("worker dividend consumer rows 不得为负")
    _US_EXECUTION_POLICY = policy
    _US_EXECUTION_POLICY_SHA256 = expected_sha
    _US_DIVIDEND_MATRIX_SHA256 = dividend_sha
    _US_DIVIDEND_CONSUMER_SHA256 = consumer_sha
    _US_DIVIDEND_CONSUMER_ROWS = consumer_rows


def _stage_execution_policy(run_dir: Path, policy: dict[str, Any]) -> Path:
    global _US_EXECUTION_POLICY, _US_EXECUTION_POLICY_SHA256

    policy = _validated_execution_policy(policy)
    path = run_dir / "execution_policy.json"
    if path.is_file():
        existing = _validated_execution_policy(_read_json(path))
        if existing != policy:
            raise RuntimeError(f"既有 execution_policy 身份漂移: {path}")
    elif path.exists():
        raise RuntimeError(f"execution_policy 路径不是普通文件: {path}")
    else:
        _atomic_json(path, policy)
    _US_EXECUTION_POLICY = policy
    _US_EXECUTION_POLICY_SHA256 = str(policy["identity_sha256"])
    os.environ["US_ABCM_EXECUTION_POLICY_PATH"] = str(path.resolve())
    os.environ["US_ABCM_EXECUTION_POLICY_SHA256"] = _US_EXECUTION_POLICY_SHA256
    return path


def _stage_dividend_identity(matrix_identity: dict[str, Any]) -> str:
    global _US_DIVIDEND_CONSUMER_ROWS, _US_DIVIDEND_CONSUMER_SHA256
    global _US_DIVIDEND_MATRIX_SHA256

    dividend_identity = matrix_identity.get(FMP_DIVIDEND_EVENT)
    if not isinstance(dividend_identity, dict):
        raise RuntimeError("preflight 缺 dividend matrix identity")
    storage_sha = str(dividend_identity.get("storage_sha256", ""))
    if not re.fullmatch(r"[0-9a-f]{64}", storage_sha):
        raise RuntimeError("preflight dividend matrix storage SHA 非法")
    consumer = matrix_identity.get("dividend_consumer_view")
    if not isinstance(consumer, dict) or consumer.get("matrix_name") != FMP_DIVIDEND_EVENT:
        raise RuntimeError("preflight dividend consumer identity 非法")
    consumer_sha = str(consumer.get("consumer_values_sha256", ""))
    consumer_rows = int(consumer.get("consumer_rows", -1))
    if not re.fullmatch(r"[0-9a-f]{64}", consumer_sha) or consumer_rows < 0:
        raise RuntimeError("preflight dividend consumer SHA/rows 非法")
    _US_DIVIDEND_MATRIX_SHA256 = storage_sha
    _US_DIVIDEND_CONSUMER_SHA256 = consumer_sha
    _US_DIVIDEND_CONSUMER_ROWS = consumer_rows
    os.environ["US_ABCM_DIVIDEND_MATRIX_SHA256"] = storage_sha
    os.environ["US_ABCM_DIVIDEND_CONSUMER_SHA256"] = consumer_sha
    os.environ["US_ABCM_DIVIDEND_CONSUMER_ROWS"] = str(consumer_rows)
    return storage_sha


def _position_quantity(account: Any, symbol: str) -> int:
    quantity = account.get_position(symbol).quantity
    try:
        return exact_share_quantity(quantity, name=f"position[{symbol}].quantity")
    except (ValueError, OverflowError) as exc:
        raise UsExecutionInvariantError(
            "持仓数量超出精确整股域或非法: "
            f"symbol={symbol} quantity={quantity!r}"
        ) from exc


def _canonical_order_book_id(value: Any, *, name: str) -> str:
    if value is None:
        raise ValueError(f"{name} 为空")
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        missing = True
    if not isinstance(missing, (bool, np.bool_)) or bool(missing):
        raise ValueError(f"{name} 为空或非标量")
    symbol = str(value).strip()
    if not symbol:
        raise ValueError(f"{name} 为空")
    return symbol


def _active_policy_symbol(
    policy: dict[str, Any],
    key: str,
    symbol: str,
    today_text: str,
) -> bool:
    active_from = policy[key].get(symbol)
    return active_from is not None and today_text >= str(active_from)


class UsFactorGroupPortfolio(StrategyBase):
    """US 项目级分组策略：NON-PIT oracle、整股下单、税前现金分红。"""

    strategy_code = "US_FACTOR_GROUP_PORTFOLIO"
    strategy_name = "US Factor Group Portfolio"
    author = "panyue"
    version = "1.0.0"
    category = "factor_analysis"
    market = "US_STOCK"
    frequency = "1d"
    description = (
        "NON-PIT oracle whole-share US factor group portfolio with gross cash dividends."
    )
    origin = "factor_analysis"

    _EVENT_COLUMNS = (
        "date",
        "order_book_id",
        "symbol",
        "reason",
        "status",
        "target_value",
        "requested_delta",
        "filled_delta",
        "position_before",
        "position_after",
        "cash_before",
        "cash_after",
        "equity_before",
        "equity_after",
        "execution_price",
        "order_id",
    )

    def __init__(
        self,
        *,
        schedule: list[tuple[pd.Timestamp, list[str]]],
        target_gross: float,
        end_date: str,
        execution_policy: dict[str, Any],
    ) -> None:
        self.schedule = schedule
        self.target_gross = float(target_gross)
        self.end_date = pd.Timestamp(end_date).normalize()
        self.execution_policy = _validated_execution_policy(execution_policy)
        self.pending_liquidations: dict[str, str] = {}
        self.latest_target_symbols: set[str] = set()
        self.exit_triggered: set[str] = set()
        self.quantity_domain_blocked: dict[str, str] = {}
        self.last_context_date: str | None = None
        self.terminal_context_holdings: dict[str, int] = {}
        self.execution_events: list[dict[str, Any]] = []
        self.cash_observations: dict[str, dict[str, Any]] = {}
        self.dividend_receivable_observations: list[dict[str, Any]] = []
        self._previous_cash_after_bar: float | None = None
        self._previous_cash_date: str | None = None

    def init(self, context: Any) -> None:
        context.next_idx = 0

    def before_trading(self, context: Any) -> None:
        """在账户 mod 完成 payable 入账后，记录隔夜现金变化。"""

        today_text = pd.Timestamp(context.now).normalize().strftime("%Y-%m-%d")
        cash_before = float(context.stock_account.total_cash)
        if not math.isfinite(cash_before):
            raise UsExecutionInvariantError(
                f"before_trading cash 非有限值: date={today_text}"
            )
        if today_text in self.cash_observations:
            raise UsExecutionInvariantError(
                f"before_trading cash 日期重复: date={today_text}"
            )
        previous_cash = self._previous_cash_after_bar
        overnight_change = (
            None if previous_cash is None else cash_before - previous_cash
        )
        observed_receivable = 0.0
        equity_minus_market_value = 0.0
        for position in context.stock_account.get_positions():
            receivable = float(getattr(position, "dividend_receivable", 0.0))
            equity_gap = float(position.equity) - float(position.market_value)
            if not math.isfinite(receivable) or receivable < 0.0:
                raise UsExecutionInvariantError(
                    "dividend_receivable 非法: "
                    f"date={today_text} symbol={position.order_book_id}"
                )
            if not math.isfinite(equity_gap):
                raise UsExecutionInvariantError(
                    "position equity-market_value 非有限: "
                    f"date={today_text} symbol={position.order_book_id}"
                )
            observed_receivable += receivable
            equity_minus_market_value += equity_gap
            if receivable > 0.0:
                self.dividend_receivable_observations.append(
                    {
                        "date": today_text,
                        "order_book_id": _canonical_order_book_id(
                            position.order_book_id,
                            name="dividend_receivable.order_book_id",
                        ),
                        "observed_receivable": receivable,
                    }
                )
        if not math.isclose(
            observed_receivable,
            equity_minus_market_value,
            rel_tol=1e-12,
            abs_tol=1e-6,
        ):
            raise UsExecutionInvariantError(
                "position equity-market_value 与 dividend_receivable 不一致: "
                f"date={today_text} receivable={observed_receivable} "
                f"equity_gap={equity_minus_market_value}"
            )
        self.cash_observations[today_text] = {
            "date": today_text,
            "previous_session": self._previous_cash_date,
            "previous_cash_after_bar": previous_cash,
            "cash_before_trading": cash_before,
            "observed_overnight_cash_change": overnight_change,
            "observed_dividend_receivable": observed_receivable,
            "position_equity_minus_market_value": equity_minus_market_value,
            "cash_after_bar": None,
        }

    def _held_symbols(self, context: Any) -> set[str]:
        account = context.stock_account
        return {
            str(symbol)
            for symbol in context.portfolio.positions.keys()
            if _position_quantity(account, str(symbol)) > 0
        }

    @staticmethod
    def _legal_close(bar_dict: Any, symbol: str) -> float | None:
        try:
            bar = bar_dict[symbol]
            values = (bar.open, bar.high, bar.low, bar.close, bar.volume)
        except Exception:  # noqa: BLE001 - provider bar absence is a legal rejection
            return None
        if not legal_ohlcv(*values):
            return None
        return float(values[3])

    def _record_event(self, **values: Any) -> None:
        canonical = _canonical_order_book_id(
            values.get("order_book_id", values.get("symbol")),
            name="execution_event.order_book_id",
        )
        values["order_book_id"] = canonical
        values.setdefault("symbol", canonical)
        self.execution_events.append(
            {column: values.get(column) for column in self._EVENT_COLUMNS}
        )

    def _submit_target(
        self,
        *,
        context: Any,
        bar_dict: Any,
        symbol: str,
        target_value: float,
        reason: str,
        today_text: str,
        running_total: float,
    ) -> tuple[float, bool]:
        from rqalpha.apis import order_shares

        account = context.stock_account
        before_quantity = _position_quantity(account, symbol)
        close = self._legal_close(bar_dict, symbol)
        if close is None:
            self._record_event(
                date=today_text,
                symbol=symbol,
                reason=reason,
                status="illegal_bar",
                target_value=float(target_value),
                requested_delta=0,
                filled_delta=0,
                position_before=before_quantity,
                position_after=before_quantity,
            )
            return running_total, False

        try:
            delta = integer_share_delta(
                before_quantity,
                target_value,
                close,
                account.total_cash,
                SINGLE_SIDE_COST,
            )
        except OverflowError as exc:
            if (
                target_value > 0.0
                and "affordable share quantity" in str(exc)
            ):
                self.quantity_domain_blocked.setdefault(symbol, today_text)
                self._record_event(
                    date=today_text,
                    symbol=symbol,
                    reason="quantity_domain_gate",
                    status="quantity_domain_buy_blocked",
                    target_value=float(target_value),
                    requested_delta=0,
                    filled_delta=0,
                    position_before=before_quantity,
                    position_after=before_quantity,
                    execution_price=close,
                )
                if before_quantity == 0:
                    return running_total, False
                self.pending_liquidations[symbol] = "quantity_domain_blocked"
                running_total, completed = self._submit_target(
                    context=context,
                    bar_dict=bar_dict,
                    symbol=symbol,
                    target_value=0.0,
                    reason="quantity_domain_blocked",
                    today_text=today_text,
                    running_total=running_total,
                )
                if completed:
                    self.pending_liquidations.pop(symbol, None)
                return running_total, False
            raise UsExecutionInvariantError(
                f"整股目标计算失败: date={today_text} symbol={symbol}"
            ) from exc
        except ValueError as exc:
            raise UsExecutionInvariantError(
                f"整股目标计算失败: date={today_text} symbol={symbol}"
            ) from exc
        if type(delta) is not int:  # bool 也必须被拒绝
            raise UsExecutionInvariantError(
                f"order_shares 数量不是原生 int: symbol={symbol} delta={delta!r}"
            )
        if delta == 0:
            completed = before_quantity == 0 if target_value == 0.0 else True
            self._record_event(
                date=today_text,
                symbol=symbol,
                reason=reason,
                status="already_at_target" if completed else "cash_rejected",
                target_value=float(target_value),
                requested_delta=0,
                filled_delta=0,
                position_before=before_quantity,
                position_after=before_quantity,
                execution_price=close,
            )
            return running_total, completed

        cash_before = float(account.total_cash)
        equity_before = float(account.get_position(symbol).equity)
        order = order_shares(symbol, delta)
        cash_after = float(account.total_cash)
        position_after = _position_quantity(account, symbol)
        equity_after = float(account.get_position(symbol).equity)
        filled_delta = position_after - before_quantity
        running_total = (
            float(running_total)
            + (cash_after - cash_before)
            + (equity_after - equity_before)
        )
        order_id = getattr(order, "order_id", None) if order is not None else None
        avg_price = getattr(order, "avg_price", None) if order is not None else None
        try:
            execution_price = float(avg_price)
        except (TypeError, ValueError, OverflowError):
            execution_price = close
        if not math.isfinite(execution_price) or execution_price <= 0.0:
            execution_price = close
        status = "filled" if filled_delta == delta else "partial_or_rejected"
        self._record_event(
            date=today_text,
            symbol=symbol,
            reason=reason,
            status=status,
            target_value=float(target_value),
            requested_delta=int(delta),
            filled_delta=int(filled_delta),
            position_before=before_quantity,
            position_after=position_after,
            cash_before=cash_before,
            cash_after=cash_after,
            equity_before=equity_before,
            equity_after=equity_after,
            execution_price=execution_price,
            order_id=str(order_id) if order_id is not None else None,
        )
        if target_value == 0.0:
            return running_total, position_after == 0
        return running_total, True

    @staticmethod
    def _assert_running_total(context: Any, running_total: float) -> None:
        actual_total = float(context.stock_account.total_value)
        if not (
            math.isfinite(actual_total)
            and math.isfinite(running_total)
            and math.isclose(
                actual_total,
                running_total,
                rel_tol=1e-12,
                abs_tol=1e-8,
            )
        ):
            raise UsExecutionInvariantError(
                "US running-total invariant violated: "
                f"incremental={running_total:.17g} actual={actual_total:.17g}"
            )

    def _assert_no_hard_non_primary(self, context: Any, today_text: str) -> None:
        violations = sorted(
            symbol
            for symbol in self._held_symbols(context)
            if _active_policy_symbol(
                self.execution_policy,
                "non_primary_from",
                symbol,
                today_text,
            )
        )
        if violations:
            raise UsExecutionInvariantError(
                "NON-PIT oracle non-primary 生效日仍有持仓，禁止 stale refund: "
                f"date={today_text} symbols={violations}"
            )

    def handle_bar(self, context: Any, bar_dict: Any) -> None:
        from rqalpha.apis import update_universe

        today = pd.Timestamp(context.now).normalize()
        today_text = today.strftime("%Y-%m-%d")
        forced_pending_at_open = {
            symbol
            for symbol, reason in self.pending_liquidations.items()
            if reason != "scheduled_rebalance_remove"
        }

        todays_exit_symbols: set[str] = set()
        held_at_open = self._held_symbols(context)
        for record in self.execution_policy["exit_by_date"].get(today_text, []):
            symbol = str(record["symbol"])
            todays_exit_symbols.add(symbol)
            self.exit_triggered.add(symbol)
            if symbol in held_at_open:
                # 生命周期退出优先级高于普通调仓清仓；一旦触发永不取消。
                self.pending_liquidations[symbol] = str(record["reason"])
            else:
                self._record_event(
                    date=today_text,
                    symbol=symbol,
                    reason=str(record["reason"]),
                    status="exit_signal_no_position",
                    requested_delta=0,
                    filled_delta=0,
                    position_before=0,
                    position_after=0,
                )

        members: list[str] | None = None
        idx = int(context.next_idx)
        if idx < len(self.schedule):
            entry_date, scheduled_members = self.schedule[idx]
            if today >= entry_date:
                context.next_idx = idx + 1
                members = [str(symbol) for symbol in scheduled_members]
                self.latest_target_symbols = set(members)

        current = self._held_symbols(context)
        target = set(members or ())
        for symbol in sorted(self.latest_target_symbols):
            if (
                self.pending_liquidations.get(symbol)
                == "scheduled_rebalance_remove"
                and self._legal_close(bar_dict, symbol) is not None
            ):
                self.pending_liquidations.pop(symbol)
                quantity = _position_quantity(context.stock_account, symbol)
                self._record_event(
                    date=today_text,
                    symbol=symbol,
                    reason="scheduled_rebalance_remove",
                    status="pending_liquidation_cancelled_reselected",
                    requested_delta=0,
                    filled_delta=0,
                    position_before=quantity,
                    position_after=quantity,
                )

        universe = sorted(
            current
            | target
            | set(self.pending_liquidations)
            | todays_exit_symbols
        )
        if universe:
            update_universe(universe)

        running_total = float(context.stock_account.total_value)
        # non-primary 生效日只允许“此前已登记”的 lifecycle/quantity
        # 强制 pending 先真实卖出。普通调仓 pending 不能借当日清仓掩盖
        # 缺失的提前强退；当日新登记的退出也不能伪装成提前退出。
        for symbol in sorted(forced_pending_at_open):
            reason = self.pending_liquidations.get(symbol)
            if reason is None or reason == "scheduled_rebalance_remove":
                continue
            running_total, completed = self._submit_target(
                context=context,
                bar_dict=bar_dict,
                symbol=symbol,
                target_value=0.0,
                reason=reason,
                today_text=today_text,
                running_total=running_total,
            )
            if completed:
                self.pending_liquidations.pop(symbol, None)

        self._assert_no_hard_non_primary(context, today_text)

        for symbol in sorted(tuple(self.pending_liquidations)):
            if symbol in forced_pending_at_open:
                # 同一 pending 每个 session 只提交一次；若 non-primary 已
                # 生效且仍有持仓，上面的硬断言已经 fail-closed。
                continue
            if (
                self.pending_liquidations[symbol]
                == "scheduled_rebalance_remove"
                and symbol in self.latest_target_symbols
            ):
                # 最新正式目标已经重新纳入该标的。非法 bar 期间保留
                # pending 作为不可交易证据，但不能让旧卖单覆盖新目标；
                # 合法 bar 恢复时由上面的确认门取消普通 pending。
                continue
            running_total, completed = self._submit_target(
                context=context,
                bar_dict=bar_dict,
                symbol=symbol,
                target_value=0.0,
                reason=self.pending_liquidations[symbol],
                today_text=today_text,
                running_total=running_total,
            )
            if completed:
                self.pending_liquidations.pop(symbol, None)

        if members is not None:
            current = self._held_symbols(context)
            for symbol in sorted(
                current - target - set(self.pending_liquidations)
            ):
                running_total, completed = self._submit_target(
                    context=context,
                    bar_dict=bar_dict,
                    symbol=symbol,
                    target_value=0.0,
                    reason="scheduled_rebalance_remove",
                    today_text=today_text,
                    running_total=running_total,
                )
                if not completed:
                    self.pending_liquidations[symbol] = (
                        "scheduled_rebalance_remove"
                    )

            denominator = len(members)
            if denominator:
                weight = self.target_gross / denominator
                for symbol in members:
                    blocked = (
                        symbol in self.pending_liquidations
                        or symbol in self.exit_triggered
                        or symbol in self.quantity_domain_blocked
                        or _active_policy_symbol(
                            self.execution_policy,
                            "non_primary_from",
                            symbol,
                            today_text,
                        )
                        or _active_policy_symbol(
                            self.execution_policy,
                            "non_common_from",
                            symbol,
                            today_text,
                        )
                    )
                    if blocked:
                        self._record_event(
                            date=today_text,
                            symbol=symbol,
                            reason="oracle_reentry_gate",
                            status="buy_blocked",
                            requested_delta=0,
                            filled_delta=0,
                            position_before=_position_quantity(
                                context.stock_account,
                                symbol,
                            ),
                            position_after=_position_quantity(
                                context.stock_account,
                                symbol,
                            ),
                        )
                        continue
                    target_value = float(running_total) * float(weight)
                    running_total, _ = self._submit_target(
                        context=context,
                        bar_dict=bar_dict,
                        symbol=symbol,
                        target_value=target_value,
                        reason="scheduled_rebalance_target",
                        today_text=today_text,
                        running_total=running_total,
                    )

        self._assert_running_total(context, running_total)
        self._assert_no_hard_non_primary(context, today_text)
        cash_after_bar = float(context.stock_account.total_cash)
        if not math.isfinite(cash_after_bar):
            raise UsExecutionInvariantError(
                f"handle_bar cash 非有限值: date={today_text}"
            )
        cash_record = self.cash_observations.get(today_text)
        if cash_record is None or cash_record.get("cash_after_bar") is not None:
            raise UsExecutionInvariantError(
                f"分红现金观测 callback 时序非法: date={today_text}"
            )
        cash_record["cash_after_bar"] = cash_after_bar
        self._previous_cash_after_bar = cash_after_bar
        self._previous_cash_date = today_text
        terminal_holdings = {
            symbol: _position_quantity(context.stock_account, symbol)
            for symbol in sorted(self._held_symbols(context))
        }
        self.last_context_date = today_text
        self.terminal_context_holdings = terminal_holdings
        if today >= self.end_date:
            unresolved = sorted(self.pending_liquidations)
            forbidden_held = sorted(
                symbol
                for symbol in terminal_holdings
                if (
                    symbol in self.exit_triggered
                    or symbol in self.quantity_domain_blocked
                    or _active_policy_symbol(
                        self.execution_policy,
                        "non_primary_from",
                        symbol,
                        today_text,
                    )
                    or _active_policy_symbol(
                        self.execution_policy,
                        "non_common_from",
                        symbol,
                        today_text,
                    )
                )
            )
            if unresolved or forbidden_held:
                raise UsExecutionInvariantError(
                    "回测终点仍有未完成清仓或禁持持仓: "
                    f"pending={unresolved} forbidden_held={forbidden_held}"
                )


def _artifact_dates(frame: pd.DataFrame, *, name: str) -> pd.DatetimeIndex:
    if "datetime" in frame.columns:
        raw = frame["datetime"]
    elif "date" in frame.columns:
        raw = frame["date"]
    else:
        raw = pd.Series(frame.index, index=frame.index)
    try:
        dates = pd.DatetimeIndex(pd.to_datetime(raw, errors="raise")).normalize()
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} 日期列非法") from exc
    if dates.isna().any():
        raise ValueError(f"{name} 日期列含 NaT")
    return dates


def _artifact_symbols(frame: pd.DataFrame, *, name: str) -> pd.Series:
    if "order_book_id" not in frame:
        raise ValueError(f"{name} 缺 canonical order_book_id")
    symbols = pd.Series(
        [
            _canonical_order_book_id(
                value,
                name=f"{name}.order_book_id[{index}]",
            )
            for index, value in frame["order_book_id"].items()
        ],
        index=frame.index,
        dtype="object",
    )
    if "symbol" in frame:
        # RQAlpha's display symbol may abbreviate dotted tickers (BRK.B -> BRK).
        # It is presentation-only, but missing/blank values still indicate a
        # malformed artefact and are rejected.
        for index, value in frame["symbol"].items():
            _canonical_order_book_id(value, name=f"{name}.symbol[{index}]")
    return symbols


def _artifact_integer_values(
    values: pd.Series,
    *,
    name: str,
    strictly_positive: bool,
) -> pd.Series:
    normalized = [
        exact_share_quantity(
            value,
            name=f"{name}[{index}]",
            strictly_positive=strictly_positive,
        )
        for index, value in values.items()
    ]
    return pd.Series(normalized, index=values.index, dtype="int64")


def _artifact_signed_integer_values(
    values: pd.Series,
    *,
    name: str,
) -> pd.Series:
    normalized: list[int] = []
    for index, value in values.items():
        if isinstance(value, bool) or not isinstance(value, (int, float, np.number)):
            raise ValueError(f"{name}[{index}] 必须为精确有符号整股")
        try:
            sign = -1 if value < 0 else 1
            magnitude = exact_share_quantity(
                abs(value),
                name=f"abs({name}[{index}])",
            )
        except (TypeError, ValueError, OverflowError) as exc:
            raise type(exc)(f"{name}[{index}] 超出精确有符号整股域") from exc
        normalized.append(sign * magnitude)
    return pd.Series(normalized, index=values.index, dtype="int64")


def _normalize_holdings(value: Any, *, name: str) -> dict[str, int]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} 必须为字典")
    holdings: dict[str, int] = {}
    for raw_symbol, raw_quantity in value.items():
        symbol = _canonical_order_book_id(raw_symbol, name=f"{name}.order_book_id")
        if symbol in holdings:
            raise ValueError(f"{name} canonical symbol 重复: {symbol}")
        try:
            quantity = exact_share_quantity(
                raw_quantity,
                name=f"{name}[{symbol}]",
            )
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"{name} 数量不是精确非负整股: symbol={symbol}") from exc
        if quantity > 0:
            holdings[symbol] = quantity
    return dict(sorted(holdings.items()))


def _reconstruct_position_ledger(
    *,
    nav: pd.Series,
    trades: pd.DataFrame,
    positions: pd.DataFrame,
) -> dict[str, Any]:
    """从逐笔成交重建每日持仓，并与 RQAlpha positions 全轴逐格核对。"""

    nav_dates = pd.DatetimeIndex(pd.to_datetime(nav.index, errors="raise")).normalize()
    if nav_dates.empty or nav_dates.has_duplicates or not nav_dates.is_monotonic_increasing:
        raise ValueError("NAV 日期轴非法，不能重建持仓")

    if trades.empty:
        normalized_trades = pd.DataFrame(
            columns=["date", "symbol", "quantity", "is_buy", "signed_quantity"]
        )
        trade_dates = pd.DatetimeIndex([])
    else:
        trade_dates = _artifact_dates(trades, name="trades")
        trade_symbols = _artifact_symbols(trades, name="trades")
        if "last_quantity" not in trades or "side" not in trades:
            raise ValueError("trades 缺 last_quantity/side")
        trade_quantities = _artifact_integer_values(
            trades["last_quantity"],
            name="trades.last_quantity",
            strictly_positive=True,
        )
        trade_side = trades["side"].astype(str).str.upper()
        is_buy = trade_side.str.endswith("BUY")
        is_sell = trade_side.str.endswith("SELL")
        if not (is_buy | is_sell).all():
            raise ValueError("trades.side 含非 BUY/SELL")
        if len(trade_dates.difference(nav_dates)):
            raise ValueError("trades 含 NAV 日期轴外成交")
        normalized_trades = pd.DataFrame(
            {
                "date": trade_dates,
                "symbol": trade_symbols.to_numpy(dtype="object"),
                "quantity": trade_quantities.to_numpy(dtype="int64"),
                "is_buy": is_buy.to_numpy(dtype=bool),
            }
        )
        normalized_trades["signed_quantity"] = [
            quantity if buy else -quantity
            for quantity, buy in zip(
                normalized_trades["quantity"],
                normalized_trades["is_buy"],
                strict=True,
            )
        ]

    if positions.empty:
        normalized_positions = pd.DataFrame(columns=["date", "symbol", "quantity"])
        position_dates = pd.DatetimeIndex([])
    else:
        position_dates = _artifact_dates(positions, name="positions")
        position_symbols = _artifact_symbols(positions, name="positions")
        if "quantity" not in positions:
            raise ValueError("positions 缺 quantity")
        position_quantities = _artifact_integer_values(
            positions["quantity"],
            name="positions.quantity",
            strictly_positive=False,
        )
        if len(position_dates.difference(nav_dates)):
            raise ValueError("positions 含 NAV 日期轴外记录")
        normalized_positions = pd.DataFrame(
            {
                "date": position_dates,
                "symbol": position_symbols.to_numpy(dtype="object"),
                "quantity": position_quantities.to_numpy(dtype="int64"),
            }
        )
    position_keys = pd.MultiIndex.from_frame(
        normalized_positions[["date", "symbol"]]
    )
    if position_keys.has_duplicates:
        raise ValueError("positions 含重复 date×symbol")

    trade_delta_by_date: dict[pd.Timestamp, dict[str, int]] = {}
    for row in normalized_trades.itertuples(index=False):
        date = pd.Timestamp(row.date).normalize()
        symbol = str(row.symbol)
        by_symbol = trade_delta_by_date.setdefault(date, {})
        combined = int(by_symbol.get(symbol, 0)) + int(row.signed_quantity)
        if abs(combined) > MAX_EXACT_SHARES:
            raise OverflowError("同日成交净额超出精确整股域")
        by_symbol[symbol] = combined

    reported_by_date: dict[pd.Timestamp, dict[str, int]] = {}
    for row in normalized_positions.itertuples(index=False):
        date = pd.Timestamp(row.date).normalize()
        reported_by_date.setdefault(date, {})[str(row.symbol)] = int(row.quantity)

    reconstructed: dict[str, int] = {}
    discrepancies: list[dict[str, Any]] = []
    for date in nav_dates:
        for symbol, delta in trade_delta_by_date.get(pd.Timestamp(date), {}).items():
            quantity = int(reconstructed.get(symbol, 0)) + int(delta)
            if quantity < 0:
                raise ValueError("成交重建得到负持仓")
            if quantity > MAX_EXACT_SHARES:
                raise OverflowError("成交重建持仓超出精确整股域")
            if quantity:
                reconstructed[symbol] = quantity
            else:
                reconstructed.pop(symbol, None)
        reported_today = {
            symbol: quantity
            for symbol, quantity in reported_by_date.get(pd.Timestamp(date), {}).items()
            if quantity > 0
        }
        for symbol in sorted(set(reconstructed) | set(reported_today)):
            expected_quantity = int(reconstructed.get(symbol, 0))
            reported_quantity = int(reported_today.get(symbol, 0))
            if expected_quantity != reported_quantity:
                discrepancies.append(
                    {
                        "date": pd.Timestamp(date).strftime("%Y-%m-%d"),
                        "symbol": symbol,
                        "quantity_from_trades": expected_quantity,
                        "quantity_from_positions": reported_quantity,
                    }
                )

    terminal_from_trades = dict(sorted(reconstructed.items()))
    terminal_from_positions = dict(
        sorted(
            (
                (symbol, quantity)
                for symbol, quantity in reported_by_date.get(
                    pd.Timestamp(nav_dates[-1]), {}
                ).items()
                if quantity > 0
            )
        )
    )
    return {
        "normalized_trades": normalized_trades,
        "terminal_from_trades": dict(sorted(terminal_from_trades.items())),
        "terminal_from_positions": dict(sorted(terminal_from_positions.items())),
        "trade_position_discrepancies": discrepancies,
        "position_rows": int(len(normalized_positions)),
        "trade_rows": int(len(normalized_trades)),
        "position_first_date": (
            None
            if position_dates.empty
            else position_dates.min().strftime("%Y-%m-%d")
        ),
        "position_last_date": (
            None
            if position_dates.empty
            else position_dates.max().strftime("%Y-%m-%d")
        ),
    }


def _build_trade_event_audit(
    *,
    events: pd.DataFrame,
    trades: pd.DataFrame,
) -> dict[str, Any]:
    """Unconditionally reconcile every non-zero execution event to trades."""

    if events.empty:
        normalized_events = pd.DataFrame(
            columns=[
                "order_id",
                "symbol",
                "filled_delta",
                "execution_price",
            ]
        )
    else:
        required_event_columns = {
            "order_book_id",
            "requested_delta",
            "filled_delta",
            "position_before",
            "position_after",
            "execution_price",
            "order_id",
        }
        missing = sorted(required_event_columns - set(events.columns))
        if missing:
            raise ValueError(f"execution_events 缺审计列: {missing}")
        event_symbols = _artifact_symbols(events, name="execution_events")
        _artifact_signed_integer_values(
            events["requested_delta"],
            name="execution_events.requested_delta",
        )
        event_delta = _artifact_signed_integer_values(
            events["filled_delta"],
            name="execution_events.filled_delta",
        )
        _artifact_integer_values(
            events["position_before"],
            name="execution_events.position_before",
            strictly_positive=False,
        )
        _artifact_integer_values(
            events["position_after"],
            name="execution_events.position_after",
            strictly_positive=False,
        )
        filled_mask = event_delta.ne(0)
        filled = events.loc[filled_mask]
        filled_ids = pd.Series(
            [
                _canonical_order_book_id(
                    value,
                    name=f"execution_events.order_id[{index}]",
                )
                for index, value in filled["order_id"].items()
            ],
            index=filled.index,
            dtype="object",
        )
        if filled_ids.duplicated().any():
            raise ValueError("execution_events 非零成交 order_id 重复")
        execution_price = pd.to_numeric(
            filled["execution_price"], errors="raise"
        ).astype(float)
        if (
            not np.isfinite(execution_price.to_numpy()).all()
            or (execution_price <= 0.0).any()
        ):
            raise ValueError("execution_events.execution_price 非正或非有限")
        normalized_events = pd.DataFrame(
            {
                "order_id": filled_ids.to_numpy(dtype="object"),
                "symbol": event_symbols.loc[filled_mask].to_numpy(dtype="object"),
                "filled_delta": event_delta.loc[filled_mask].to_numpy(dtype="int64"),
                "execution_price": execution_price.to_numpy(dtype=float),
            }
        )

    if trades.empty:
        grouped_trades: dict[str, dict[str, Any]] = {}
    else:
        required_trade_columns = {
            "order_id",
            "order_book_id",
            "side",
            "last_quantity",
            "transaction_cost",
        }
        missing = sorted(required_trade_columns - set(trades.columns))
        if missing:
            raise ValueError(f"trades 缺审计列: {missing}")
        trade_symbols = _artifact_symbols(trades, name="trades")
        trade_quantity = _artifact_integer_values(
            trades["last_quantity"],
            name="trades.last_quantity",
            strictly_positive=True,
        )
        side = trades["side"].astype(str).str.upper()
        buy = side.str.endswith("BUY")
        sell = side.str.endswith("SELL")
        if not (buy | sell).all():
            raise ValueError("trades.side 含非 BUY/SELL")
        costs = pd.to_numeric(trades["transaction_cost"], errors="raise").astype(
            float
        )
        if not np.isfinite(costs.to_numpy()).all() or (costs < 0.0).any():
            raise ValueError("trades.transaction_cost 非法")
        order_ids = [
            _canonical_order_book_id(value, name=f"trades.order_id[{index}]")
            for index, value in trades["order_id"].items()
        ]
        grouped_trades = {}
        for order_id, symbol, quantity, is_buy, cost in zip(
            order_ids,
            trade_symbols,
            trade_quantity,
            buy,
            costs,
            strict=True,
        ):
            signed = int(quantity) if bool(is_buy) else -int(quantity)
            record = grouped_trades.setdefault(
                order_id,
                {"symbol": str(symbol), "signed_quantity": 0, "cost": 0.0},
            )
            if record["symbol"] != str(symbol):
                raise ValueError(f"同一 order_id 对应多个 order_book_id: {order_id}")
            combined = int(record["signed_quantity"]) + signed
            if abs(combined) > MAX_EXACT_SHARES:
                raise OverflowError("trade order 聚合数量超出精确整股域")
            record["signed_quantity"] = combined
            record["cost"] = float(record["cost"]) + float(cost)
            if not math.isfinite(record["cost"]):
                raise OverflowError("trade order 聚合费率金额溢出")

    event_by_order = {
        str(row.order_id): {
            "symbol": str(row.symbol),
            "filled_delta": int(row.filled_delta),
            "execution_price": float(row.execution_price),
        }
        for row in normalized_events.itertuples(index=False)
    }
    event_ids = set(event_by_order)
    trade_ids = set(grouped_trades)
    events_only = sorted(event_ids - trade_ids)
    trades_only = sorted(trade_ids - event_ids)
    quantity_mismatches: list[dict[str, Any]] = []
    symbol_mismatches: list[dict[str, str]] = []
    cost_mismatches: list[dict[str, Any]] = []
    reconciled_orders: list[dict[str, Any]] = []
    for order_id in sorted(event_ids & trade_ids):
        event = event_by_order[order_id]
        trade = grouped_trades[order_id]
        if event["symbol"] != trade["symbol"]:
            symbol_mismatches.append(
                {
                    "order_id": order_id,
                    "event_order_book_id": event["symbol"],
                    "trade_order_book_id": trade["symbol"],
                }
            )
        if event["filled_delta"] != int(trade["signed_quantity"]):
            quantity_mismatches.append(
                {
                    "order_id": order_id,
                    "event_filled_delta": event["filled_delta"],
                    "trade_signed_quantity": int(trade["signed_quantity"]),
                }
            )
        expected_cost = (
            abs(event["filled_delta"])
            * event["execution_price"]
            * SINGLE_SIDE_COST
        )
        actual_cost = float(trade["cost"])
        if not math.isclose(
            actual_cost,
            expected_cost,
            rel_tol=1e-10,
            abs_tol=1e-7,
        ):
            cost_mismatches.append(
                {
                    "order_id": order_id,
                    "actual_cost": actual_cost,
                    "expected_cost": expected_cost,
                }
            )
        reconciled_orders.append(
            {
                "order_id": order_id,
                "order_book_id": event["symbol"],
                "filled_delta": event["filled_delta"],
                "transaction_cost": actual_cost,
                "expected_cost": expected_cost,
            }
        )

    failure_reasons: list[str] = []
    if events_only or trades_only:
        failure_reasons.append("order_id_set_mismatch")
    if symbol_mismatches:
        failure_reasons.append("order_book_id_mismatch")
    if quantity_mismatches:
        failure_reasons.append("order_quantity_mismatch")
    if cost_mismatches:
        failure_reasons.append("proportional_cost_mismatch")
    payload = {
        "version": TRADE_EVENT_AUDIT_VERSION,
        "status": "PASS" if not failure_reasons else "FAIL",
        "single_side_cost": SINGLE_SIDE_COST,
        "event_rows": int(len(events)),
        "filled_event_rows": int(len(normalized_events)),
        "trade_rows": int(len(trades)),
        "event_order_ids": sorted(event_ids),
        "trade_order_ids": sorted(trade_ids),
        "events_only_order_ids": events_only,
        "trades_only_order_ids": trades_only,
        "symbol_mismatches": symbol_mismatches,
        "quantity_mismatches": quantity_mismatches,
        "cost_mismatches": cost_mismatches,
        "reconciled_orders": reconciled_orders,
        "failure_reasons": failure_reasons,
    }
    return {**payload, "identity_sha256": _identity_sha256(payload)}


def _require_trade_event_pass(audit: dict[str, Any]) -> None:
    if audit.get("status") != "PASS" or audit.get("failure_reasons"):
        raise UsExecutionInvariantError(
            "trade/event gate FAIL: "
            f"reasons={audit.get('failure_reasons')}"
        )


def _build_position_lifecycle_audit(
    *,
    nav: pd.Series,
    trades: pd.DataFrame,
    positions: pd.DataFrame,
    execution_policy: dict[str, Any],
    expected_end_date: str,
    terminal_context_date: str | None,
    terminal_context_holdings: Any,
    pending_liquidations: Any,
    exit_triggered: Any,
    quantity_domain_blocked: Any = None,
) -> dict[str, Any]:
    policy = _validated_execution_policy(execution_policy)
    ledger = _reconstruct_position_ledger(
        nav=nav,
        trades=trades,
        positions=positions,
    )
    expected_end = pd.Timestamp(expected_end_date).normalize()
    nav_end = pd.Timestamp(nav.index[-1]).normalize()
    context_end = (
        None
        if terminal_context_date is None
        else pd.Timestamp(terminal_context_date).normalize()
    )
    context_holdings = _normalize_holdings(
        terminal_context_holdings,
        name="terminal_context_holdings",
    )
    pending = _normalize_holdings(
        {
            str(symbol): 1 for symbol in pending_liquidations
        }
        if isinstance(pending_liquidations, dict)
        else pending_liquidations,
        name="pending_liquidations",
    )
    pending_reasons = (
        {str(symbol): str(reason) for symbol, reason in pending_liquidations.items()}
        if isinstance(pending_liquidations, dict)
        else {}
    )
    if not isinstance(exit_triggered, (list, tuple, set, frozenset)):
        raise ValueError("exit_triggered 必须为序列")
    observed_exit_triggered = sorted({str(symbol) for symbol in exit_triggered})
    if quantity_domain_blocked is None:
        quantity_blocked_from: dict[str, str] = {}
    elif isinstance(quantity_domain_blocked, dict):
        quantity_blocked_from = {
            str(symbol): pd.Timestamp(date_text).normalize().strftime("%Y-%m-%d")
            for symbol, date_text in quantity_domain_blocked.items()
            if pd.Timestamp(date_text).normalize() <= expected_end
        }
    else:
        raise ValueError("quantity_domain_blocked 必须为 mapping")

    first_exit_by_symbol: dict[str, str] = {}
    for date_text, records in sorted(policy["exit_by_date"].items()):
        date = pd.Timestamp(date_text).normalize()
        if date > expected_end:
            continue
        for record in records:
            symbol = str(record["symbol"])
            first_exit_by_symbol.setdefault(symbol, date.strftime("%Y-%m-%d"))
    expected_exit_triggered = sorted(first_exit_by_symbol)

    normalized_trades = ledger["normalized_trades"]
    post_exit_buys: list[dict[str, Any]] = []
    blocked_from = {
        str(symbol): str(date_text)
        for symbol, date_text in policy["blocked_from"].items()
        if pd.Timestamp(date_text).normalize() <= expected_end
    }
    for symbol, date_text in quantity_blocked_from.items():
        current = blocked_from.get(symbol)
        if current is None or date_text < current:
            blocked_from[symbol] = date_text
    post_block_buys: list[dict[str, Any]] = []
    for row in normalized_trades.loc[normalized_trades["is_buy"]].itertuples(
        index=False
    ):
        exit_date = first_exit_by_symbol.get(str(row.symbol))
        if exit_date is not None and pd.Timestamp(row.date) >= pd.Timestamp(exit_date):
            post_exit_buys.append(
                {
                    "date": pd.Timestamp(row.date).strftime("%Y-%m-%d"),
                    "symbol": str(row.symbol),
                    "quantity": int(row.quantity),
                    "first_exit_date": exit_date,
                }
            )
        block_date = blocked_from.get(str(row.symbol))
        if block_date is not None and pd.Timestamp(row.date) >= pd.Timestamp(block_date):
            post_block_buys.append(
                {
                    "date": pd.Timestamp(row.date).strftime("%Y-%m-%d"),
                    "symbol": str(row.symbol),
                    "quantity": int(row.quantity),
                    "blocked_from": block_date,
                }
            )

    forbidden_symbols = set(expected_exit_triggered)
    forbidden_symbols.update(quantity_blocked_from)
    for key in ("non_primary_from", "non_common_from"):
        forbidden_symbols.update(
            str(symbol)
            for symbol, date_text in policy[key].items()
            if pd.Timestamp(date_text).normalize() <= expected_end
        )
    terminal_from_trades = ledger["terminal_from_trades"]
    terminal_forbidden = {
        symbol: quantity
        for symbol, quantity in terminal_from_trades.items()
        if symbol in forbidden_symbols
    }
    terminal_untradeable = {
        symbol: {
            "quantity": quantity,
            "last_legal_bar": policy["last_legal_bar_by_symbol"].get(symbol),
            "expected_end_date": expected_end.strftime("%Y-%m-%d"),
        }
        for symbol, quantity in terminal_from_trades.items()
        if policy["last_legal_bar_by_symbol"].get(symbol)
        != expected_end.strftime("%Y-%m-%d")
    }
    missing_exit_triggered = sorted(
        set(expected_exit_triggered) - set(observed_exit_triggered)
    )
    unexpected_exit_triggered = sorted(
        set(observed_exit_triggered) - set(expected_exit_triggered)
    )

    failure_reasons: list[str] = []
    if nav_end != expected_end:
        failure_reasons.append("nav_end_mismatch")
    if context_end != expected_end:
        failure_reasons.append("context_end_mismatch")
    if ledger["trade_position_discrepancies"]:
        failure_reasons.append("trade_position_mismatch")
    if terminal_from_trades != ledger["terminal_from_positions"]:
        failure_reasons.append("terminal_positions_mismatch")
    if terminal_from_trades != context_holdings:
        failure_reasons.append("terminal_context_mismatch")
    if pending:
        failure_reasons.append("pending_liquidations")
    if missing_exit_triggered or unexpected_exit_triggered:
        failure_reasons.append("exit_triggered_mismatch")
    if post_block_buys:
        failure_reasons.append("post_block_buy")
    if terminal_forbidden:
        failure_reasons.append("terminal_forbidden_holdings")
    if terminal_untradeable:
        failure_reasons.append("terminal_without_final_legal_bar")

    payload = {
        "version": POSITION_LIFECYCLE_AUDIT_VERSION,
        "status": "PASS" if not failure_reasons else "FAIL",
        "execution_policy_sha256": policy["identity_sha256"],
        "expected_end_date": expected_end.strftime("%Y-%m-%d"),
        "nav_end_date": nav_end.strftime("%Y-%m-%d"),
        "terminal_context_date": (
            context_end.strftime("%Y-%m-%d") if context_end is not None else None
        ),
        "position_first_date": ledger["position_first_date"],
        "position_last_date": ledger["position_last_date"],
        "position_storage_semantics": "sparse_positive_holdings",
        "trade_rows": ledger["trade_rows"],
        "position_rows": ledger["position_rows"],
        "terminal_holdings_from_trades": terminal_from_trades,
        "terminal_holdings_from_positions": ledger["terminal_from_positions"],
        "terminal_context_holdings": context_holdings,
        "pending_liquidations": dict(sorted(pending_reasons.items())),
        "exit_triggered": observed_exit_triggered,
        "expected_exit_triggered": expected_exit_triggered,
        "blocked_from": dict(sorted(blocked_from.items())),
        "quantity_domain_blocked": dict(sorted(quantity_blocked_from.items())),
        "missing_exit_triggered": missing_exit_triggered,
        "unexpected_exit_triggered": unexpected_exit_triggered,
        "terminal_forbidden_holdings": dict(sorted(terminal_forbidden.items())),
        "terminal_untradeable_holdings": dict(sorted(terminal_untradeable.items())),
        "post_exit_buys": post_exit_buys,
        "post_block_buys": post_block_buys,
        "trade_position_discrepancies": ledger[
            "trade_position_discrepancies"
        ],
        "failure_reasons": failure_reasons,
        "gates": {
            "nav_to_expected_end": "PASS" if nav_end == expected_end else "FAIL",
            "context_to_expected_end": (
                "PASS" if context_end == expected_end else "FAIL"
            ),
            "trades_positions_reconciled": (
                "PASS"
                if not ledger["trade_position_discrepancies"]
                else "FAIL"
            ),
            "terminal_context_reconciled": (
                "PASS" if terminal_from_trades == context_holdings else "FAIL"
            ),
            "pending_liquidations_zero": "PASS" if not pending else "FAIL",
            "post_block_buys_zero": "PASS" if not post_block_buys else "FAIL",
            "terminal_forbidden_holdings_zero": (
                "PASS" if not terminal_forbidden else "FAIL"
            ),
            "terminal_last_legal_bar_to_expected_end": (
                "PASS" if not terminal_untradeable else "FAIL"
            ),
        },
    }
    return {**payload, "identity_sha256": _identity_sha256(payload)}


def _require_position_lifecycle_pass(audit: dict[str, Any]) -> None:
    if audit.get("status") != "PASS" or audit.get("failure_reasons"):
        raise UsExecutionInvariantError(
            "position lifecycle gate FAIL: "
            f"reasons={audit.get('failure_reasons')}"
        )


def _portfolio_with_cash_observations(
    portfolio: pd.DataFrame,
    observations: dict[str, dict[str, Any]],
) -> pd.DataFrame:
    if not isinstance(portfolio, pd.DataFrame) or portfolio.empty:
        raise UsExecutionInvariantError("RQAlpha portfolio 为空，无法审计分红现金")
    frame = portfolio.copy()
    frame.index = pd.DatetimeIndex(
        pd.to_datetime(frame.index, errors="raise")
    ).normalize()
    frame.index.name = "date"
    if frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
        raise UsExecutionInvariantError("RQAlpha portfolio 日期轴非法")
    records = pd.DataFrame(list(observations.values()))
    if records.empty or "date" not in records.columns:
        raise UsExecutionInvariantError("策略未产出分红现金观测")
    records["date"] = pd.to_datetime(records["date"], errors="raise").dt.normalize()
    records = records.set_index("date").sort_index()
    if records.index.has_duplicates or not records.index.equals(frame.index):
        raise UsExecutionInvariantError("分红现金观测与 portfolio 日期轴不一致")
    required = {
        "previous_session",
        "previous_cash_after_bar",
        "cash_before_trading",
        "observed_overnight_cash_change",
        "observed_dividend_receivable",
        "position_equity_minus_market_value",
        "cash_after_bar",
    }
    if set(records.columns) != required:
        raise UsExecutionInvariantError("分红现金观测列集合漂移")
    for column in (
        "previous_cash_after_bar",
        "cash_before_trading",
        "observed_overnight_cash_change",
        "observed_dividend_receivable",
        "position_equity_minus_market_value",
        "cash_after_bar",
    ):
        records[column] = pd.to_numeric(records[column], errors="coerce")
    if records["cash_before_trading"].isna().any() or records[
        "cash_after_bar"
    ].isna().any():
        raise UsExecutionInvariantError("分红现金观测含空 cash")
    if not np.isfinite(
        records[
            [
                "cash_before_trading",
                "cash_after_bar",
                "observed_dividend_receivable",
                "position_equity_minus_market_value",
            ]
        ].to_numpy(dtype=float)
    ).all():
        raise UsExecutionInvariantError("分红现金观测含非有限 cash")
    expected_previous = pd.Series(
        [None, *frame.index[:-1].strftime("%Y-%m-%d").tolist()],
        index=frame.index,
        dtype="object",
    )
    actual_previous = records["previous_session"].where(
        records["previous_session"].notna(), None
    )
    if actual_previous.tolist() != expected_previous.tolist():
        raise UsExecutionInvariantError("分红现金观测 previous_session 链漂移")
    if not pd.isna(records["previous_cash_after_bar"].iloc[0]) or not pd.isna(
        records["observed_overnight_cash_change"].iloc[0]
    ):
        raise UsExecutionInvariantError("分红现金观测首日必须无前值")
    previous_cash = records["previous_cash_after_bar"].iloc[1:].to_numpy(
        dtype=float
    )
    prior_after = records["cash_after_bar"].iloc[:-1].to_numpy(dtype=float)
    if not np.array_equal(previous_cash, prior_after):
        raise UsExecutionInvariantError("分红现金观测跨日 cash 链不一致")
    recomputed_change = (
        records["cash_before_trading"].iloc[1:].to_numpy(dtype=float)
        - previous_cash
    )
    recorded_change = records["observed_overnight_cash_change"].iloc[1:].to_numpy(
        dtype=float
    )
    if not np.array_equal(recomputed_change, recorded_change):
        raise UsExecutionInvariantError("分红隔夜现金变化独立复算漂移")
    if "cash" not in frame.columns:
        raise UsExecutionInvariantError("RQAlpha portfolio 缺 cash")
    analyser_cash = pd.to_numeric(frame["cash"], errors="coerce").to_numpy(
        dtype=float
    )
    if not np.isfinite(analyser_cash).all() or not np.allclose(
        analyser_cash,
        records["cash_after_bar"].to_numpy(dtype=float),
        rtol=0.0,
        atol=5.1e-4,
    ):
        raise UsExecutionInvariantError("RQAlpha analyser cash 与策略精确 cash 不一致")
    for column in ("total_value", "market_value"):
        if column not in frame.columns:
            raise UsExecutionInvariantError(f"RQAlpha portfolio 缺 {column}")
    analyser_receivable = (
        pd.to_numeric(frame["total_value"], errors="coerce")
        - pd.to_numeric(frame["cash"], errors="coerce")
        - pd.to_numeric(frame["market_value"], errors="coerce")
    ).to_numpy(dtype=float)
    if not np.isfinite(analyser_receivable).all() or not np.allclose(
        analyser_receivable,
        records["observed_dividend_receivable"].to_numpy(dtype=float),
        rtol=0.0,
        atol=1.6e-3,
    ):
        raise UsExecutionInvariantError(
            "RQAlpha portfolio value-cash-market_value 与应收分红不一致"
        )
    return frame.join(records)


def _position_quantity_lookup(positions: pd.DataFrame) -> dict[tuple[pd.Timestamp, str], int]:
    if not isinstance(positions, pd.DataFrame):
        raise TypeError("positions 必须是 DataFrame")
    if positions.empty:
        return {}
    symbol_column = (
        "order_book_id" if "order_book_id" in positions.columns else "symbol"
    )
    if symbol_column not in positions.columns or "quantity" not in positions.columns:
        raise ValueError("positions 缺 symbol/quantity")
    dates = _artifact_dates(positions, name="positions.parquet")
    symbols = positions[symbol_column].map(
        lambda value: _canonical_order_book_id(value, name="positions.symbol")
    )
    raw_quantity = pd.to_numeric(positions["quantity"], errors="coerce").to_numpy(
        dtype=float
    )
    if (
        not np.isfinite(raw_quantity).all()
        or (raw_quantity < 0.0).any()
        or (raw_quantity > MAX_EXACT_SHARES).any()
        or not np.array_equal(raw_quantity, np.rint(raw_quantity))
    ):
        raise ValueError("positions quantity 不是非负精确整股")
    keys = list(zip(dates, symbols, strict=True))
    if len(set(keys)) != len(keys):
        raise ValueError("positions (date,symbol) 重复")
    return {
        (pd.Timestamp(date).normalize(), str(symbol)): int(quantity)
        for (date, symbol), quantity in zip(keys, raw_quantity, strict=True)
        if int(quantity) > 0
    }


def _compute_consumed_dividend_events(
    *,
    events: pd.DataFrame,
    positions: pd.DataFrame,
    universe: list[str] | tuple[str, ...],
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    start = pd.Timestamp(start_date).normalize()
    end = pd.Timestamp(end_date).normalize()
    if start > end:
        raise ValueError("dividend audit start 晚于 end")
    universe_set = {
        _canonical_order_book_id(value, name="dividend.universe")
        for value in universe
    }
    source = events.loc[:, DIVIDEND_EVENT_COLUMNS].copy()
    source = source.loc[
        source["order_book_id"].isin(universe_set)
        & source["ex_dividend_date"].between(start, end)
    ].copy()
    source = source.sort_values(
        ["order_book_id", "book_closure_date"], kind="mergesort"
    ).reset_index(drop=True)
    quantity_lookup = _position_quantity_lookup(positions)
    entitlement = [
        quantity_lookup.get(
            (pd.Timestamp(book_date).normalize(), str(symbol)), 0
        )
        for symbol, book_date in zip(
            source["order_book_id"],
            source["book_closure_date"],
            strict=True,
        )
    ]
    source["entitlement_shares"] = pd.Series(entitlement, dtype="int64")
    source["expected_cash"] = (
        source["entitlement_shares"].astype("float64")
        * source["dividend_cash_before_tax"].astype("float64")
        / source["round_lot"].astype("float64")
    )
    source["payment_within_run"] = source["payable_date"].le(end)
    return source.loc[:, DIVIDEND_CONSUMED_COLUMNS]


def _consumed_dividend_events_sha256(events: pd.DataFrame) -> str:
    normalized = events.loc[:, DIVIDEND_CONSUMED_COLUMNS].copy()
    for column in (
        "announcement_date",
        "ex_dividend_date",
        "book_closure_date",
        "payable_date",
    ):
        normalized[column] = normalized[column].map(
            lambda value: None
            if pd.isna(value)
            else pd.Timestamp(value).strftime("%Y-%m-%d")
        )
    normalized["entitlement_shares"] = normalized["entitlement_shares"].astype(
        "int64"
    )
    normalized["payment_within_run"] = normalized["payment_within_run"].astype(
        bool
    )
    return hashlib.sha256(
        _canonical_json(normalized.to_dict("records"))
    ).hexdigest()


def _normalized_dividend_receivables(records: pd.DataFrame) -> pd.DataFrame:
    columns = ("date", "order_book_id", "observed_receivable")
    if not isinstance(records, pd.DataFrame):
        raise TypeError("dividend receivables 必须是 DataFrame")
    if records.empty:
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "order_book_id": pd.Series(dtype="object"),
                "observed_receivable": pd.Series(dtype="float64"),
            }
        )
    if set(records.columns) != set(columns):
        raise ValueError("dividend receivables 列集合漂移")
    frame = records.loc[:, columns].copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    frame["order_book_id"] = frame["order_book_id"].map(
        lambda value: _canonical_order_book_id(
            value, name="dividend_receivable.order_book_id"
        )
    )
    frame["observed_receivable"] = pd.to_numeric(
        frame["observed_receivable"], errors="coerce"
    )
    values = frame["observed_receivable"].to_numpy(dtype=float)
    if frame["date"].isna().any() or not np.isfinite(values).all() or (values <= 0).any():
        raise ValueError("dividend receivables 日期/金额非法")
    if frame.duplicated(["date", "order_book_id"]).any():
        raise ValueError("dividend receivables (date,symbol) 重复")
    return frame.sort_values(
        ["date", "order_book_id"], kind="mergesort"
    ).reset_index(drop=True)


def _dividend_receivables_sha256(records: pd.DataFrame) -> str:
    frame = _normalized_dividend_receivables(records)
    normalized = frame.copy()
    normalized["date"] = normalized["date"].dt.strftime("%Y-%m-%d")
    return hashlib.sha256(
        _canonical_json(normalized.to_dict("records"))
    ).hexdigest()


def _build_dividend_audit(
    *,
    consumed_events: pd.DataFrame,
    receivables: pd.DataFrame,
    portfolio: pd.DataFrame,
    dividend_matrix_sha256: str,
    expected_end_date: str,
) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9a-f]{64}", dividend_matrix_sha256):
        raise ValueError("dividend audit matrix SHA 非法")
    if list(consumed_events.columns) != list(DIVIDEND_CONSUMED_COLUMNS):
        raise ValueError("consumed dividend event 列集合/顺序漂移")
    events = consumed_events.copy()
    for column in (
        "announcement_date",
        "ex_dividend_date",
        "book_closure_date",
        "payable_date",
    ):
        events[column] = pd.to_datetime(events[column], errors="coerce").dt.normalize()
    if events[["ex_dividend_date", "book_closure_date", "payable_date"]].isna().any().any():
        raise ValueError("consumed dividend event 含无效必需日期")
    events["entitlement_shares"] = pd.to_numeric(
        events["entitlement_shares"], errors="coerce"
    )
    events["expected_cash"] = pd.to_numeric(events["expected_cash"], errors="coerce")
    if (
        events["entitlement_shares"].isna().any()
        or (events["entitlement_shares"] < 0).any()
        or not np.array_equal(
            events["entitlement_shares"].to_numpy(dtype=float),
            np.rint(events["entitlement_shares"].to_numpy(dtype=float)),
        )
        or not np.isfinite(events["expected_cash"].to_numpy(dtype=float)).all()
        or (events["expected_cash"] < 0.0).any()
    ):
        raise ValueError("consumed dividend entitlement/cash 非法")
    recomputed_cash = (
        events["entitlement_shares"].astype(float)
        * events["dividend_cash_before_tax"].astype(float)
        / events["round_lot"].astype(float)
    )
    if not np.array_equal(
        recomputed_cash.to_numpy(dtype=float),
        events["expected_cash"].to_numpy(dtype=float),
    ):
        raise ValueError("consumed dividend expected_cash 独立复算漂移")

    frame = portfolio.copy()
    frame.index = pd.DatetimeIndex(pd.to_datetime(frame.index, errors="raise")).normalize()
    if frame.empty or frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
        raise ValueError("portfolio dividend audit 日期轴非法")
    required_portfolio = {
        "cash",
        "total_value",
        "market_value",
        "previous_session",
        "cash_before_trading",
        "previous_cash_after_bar",
        "observed_overnight_cash_change",
        "cash_after_bar",
        "observed_dividend_receivable",
        "position_equity_minus_market_value",
    }
    missing_portfolio = sorted(required_portfolio - set(frame.columns))
    if missing_portfolio:
        raise ValueError(f"portfolio 缺 dividend cash 证据: {missing_portfolio}")
    numeric_portfolio_columns = (
        "cash",
        "total_value",
        "market_value",
        "cash_before_trading",
        "previous_cash_after_bar",
        "observed_overnight_cash_change",
        "cash_after_bar",
        "observed_dividend_receivable",
        "position_equity_minus_market_value",
    )
    for column in numeric_portfolio_columns:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if (
        not pd.isna(frame["previous_cash_after_bar"].iloc[0])
        or not pd.isna(frame["observed_overnight_cash_change"].iloc[0])
    ):
        raise ValueError("portfolio dividend cash 首日前值非法")
    expected_previous_session = [
        None,
        *frame.index[:-1].strftime("%Y-%m-%d").tolist(),
    ]
    actual_previous_session = frame["previous_session"].where(
        frame["previous_session"].notna(), None
    ).tolist()
    if actual_previous_session != expected_previous_session:
        raise ValueError("portfolio dividend previous_session 链漂移")
    previous_cash = frame["previous_cash_after_bar"].iloc[1:].to_numpy(dtype=float)
    shifted_after = frame["cash_after_bar"].iloc[:-1].to_numpy(dtype=float)
    if not np.array_equal(previous_cash, shifted_after):
        raise ValueError("portfolio dividend previous cash 链漂移")
    recomputed_overnight = (
        frame["cash_before_trading"].iloc[1:].to_numpy(dtype=float)
        - previous_cash
    )
    if not np.array_equal(
        recomputed_overnight,
        frame["observed_overnight_cash_change"].iloc[1:].to_numpy(dtype=float),
    ):
        raise ValueError("portfolio dividend overnight cash 独立复算漂移")
    if not np.allclose(
        frame["cash"].to_numpy(dtype=float),
        frame["cash_after_bar"].to_numpy(dtype=float),
        rtol=0.0,
        atol=5.1e-4,
    ):
        raise ValueError("portfolio analyser/strategy cash 漂移")
    analyser_receivable = (
        frame["total_value"] - frame["cash"] - frame["market_value"]
    )
    if not np.allclose(
        analyser_receivable.to_numpy(dtype=float),
        frame["observed_dividend_receivable"].to_numpy(dtype=float),
        rtol=0.0,
        atol=1.6e-3,
    ):
        raise ValueError("portfolio analyser receivable 聚合漂移")
    observed = pd.to_numeric(
        frame["observed_overnight_cash_change"], errors="coerce"
    )
    if not pd.isna(observed.iloc[0]) or observed.iloc[1:].isna().any():
        raise ValueError("portfolio overnight cash 观测空值位置非法")
    if not np.isfinite(observed.iloc[1:].to_numpy(dtype=float)).all():
        raise ValueError("portfolio overnight cash 含非有限值")

    end = pd.Timestamp(expected_end_date).normalize()
    payable = events.loc[events["payable_date"].le(end)].copy()
    expected_daily = payable.groupby("payable_date", sort=True)["expected_cash"].sum()
    expected_on_axis = expected_daily.reindex(frame.index, fill_value=0.0).astype(float)
    if len(expected_daily.index.difference(frame.index)):
        raise ValueError("dividend payable_date 不在 portfolio 日期轴")
    observed_comparable = observed.fillna(0.0).astype(float)
    delta = observed_comparable - expected_on_axis
    tolerance = np.maximum(
        1e-6,
        1e-12
        * np.maximum(
            1.0,
            np.maximum(
                np.abs(observed_comparable.to_numpy(dtype=float)),
                np.abs(expected_on_axis.to_numpy(dtype=float)),
            ),
        ),
    )
    mismatched = np.abs(delta.to_numpy(dtype=float)) > tolerance
    mismatch_records = [
        {
            "date": frame.index[pos].strftime("%Y-%m-%d"),
            "expected_cash": float(expected_on_axis.iloc[pos]),
            "observed_cash": float(observed_comparable.iloc[pos]),
            "delta": float(delta.iloc[pos]),
            "tolerance": float(tolerance[pos]),
        }
        for pos in np.flatnonzero(mismatched)[:100]
    ]
    failure_reasons = []
    if mismatch_records:
        failure_reasons.append("daily_dividend_cash_mismatch")
    if consumed_events.duplicated(["order_book_id", "book_closure_date"]).any():
        failure_reasons.append("duplicate_consumed_event")

    actual_receivables = _normalized_dividend_receivables(receivables)
    expected_receivable_rows: list[dict[str, Any]] = []
    for event in events.itertuples(index=False):
        expected_cash = float(event.expected_cash)
        if expected_cash <= 0.0 or event.payable_date <= event.ex_dividend_date:
            continue
        active_dates = frame.index[
            (frame.index >= event.ex_dividend_date)
            & (frame.index < event.payable_date)
        ]
        expected_receivable_rows.extend(
            {
                "date": date,
                "order_book_id": str(event.order_book_id),
                "expected_receivable": expected_cash,
            }
            for date in active_dates
        )
    expected_receivables = pd.DataFrame(
        expected_receivable_rows,
        columns=("date", "order_book_id", "expected_receivable"),
    )
    expected_receivables["date"] = pd.to_datetime(
        expected_receivables["date"], errors="raise"
    )
    expected_receivables["order_book_id"] = expected_receivables[
        "order_book_id"
    ].astype("object")
    expected_receivables["expected_receivable"] = pd.to_numeric(
        expected_receivables["expected_receivable"], errors="raise"
    ).astype("float64")
    if not expected_receivables.empty:
        expected_receivables = (
            expected_receivables.groupby(
                ["date", "order_book_id"], as_index=False, sort=True
            )["expected_receivable"]
            .sum()
            .sort_values(["date", "order_book_id"], kind="mergesort")
            .reset_index(drop=True)
        )
    receivable_comparison = expected_receivables.merge(
        actual_receivables,
        on=["date", "order_book_id"],
        how="outer",
        validate="one_to_one",
    ).fillna({"expected_receivable": 0.0, "observed_receivable": 0.0})
    receivable_comparison["delta"] = (
        receivable_comparison["observed_receivable"]
        - receivable_comparison["expected_receivable"]
    )
    receivable_tolerance = np.maximum(
        1e-6,
        1e-12
        * np.maximum(
            1.0,
            np.maximum(
                np.abs(
                    receivable_comparison["observed_receivable"].to_numpy(
                        dtype=float
                    )
                ),
                np.abs(
                    receivable_comparison["expected_receivable"].to_numpy(
                        dtype=float
                    )
                ),
            ),
        ),
    )
    receivable_bad = (
        np.abs(receivable_comparison["delta"].to_numpy(dtype=float))
        > receivable_tolerance
    )
    receivable_mismatches = [
        {
            "date": pd.Timestamp(row.date).strftime("%Y-%m-%d"),
            "order_book_id": str(row.order_book_id),
            "expected_receivable": float(row.expected_receivable),
            "observed_receivable": float(row.observed_receivable),
            "delta": float(row.delta),
            "tolerance": float(receivable_tolerance[pos]),
        }
        for pos, row in enumerate(receivable_comparison.itertuples(index=False))
        if receivable_bad[pos]
    ][:100]
    if receivable_mismatches:
        failure_reasons.append("daily_symbol_receivable_mismatch")

    expected_receivable_daily = (
        expected_receivables.groupby("date")["expected_receivable"].sum()
        if not expected_receivables.empty
        else pd.Series(dtype="float64")
    )
    expected_receivable_axis = expected_receivable_daily.reindex(
        frame.index, fill_value=0.0
    ).astype(float)
    observed_receivable_axis = pd.to_numeric(
        frame["observed_dividend_receivable"], errors="coerce"
    ).astype(float)
    observed_equity_gap = pd.to_numeric(
        frame["position_equity_minus_market_value"], errors="coerce"
    ).astype(float)
    if (
        not np.isfinite(observed_receivable_axis.to_numpy()).all()
        or not np.isfinite(observed_equity_gap.to_numpy()).all()
        or not np.allclose(
            observed_receivable_axis,
            expected_receivable_axis,
            rtol=1e-12,
            atol=1e-6,
        )
        or not np.allclose(
            observed_equity_gap,
            expected_receivable_axis,
            rtol=1e-12,
            atol=1e-6,
        )
    ):
        failure_reasons.append("daily_aggregate_receivable_mismatch")

    event_contract = events.loc[:, DIVIDEND_EVENT_COLUMNS]
    payload = {
        "version": DIVIDEND_AUDIT_VERSION,
        "status": "PASS" if not failure_reasons else "FAIL",
        "matrix_name": FMP_DIVIDEND_EVENT,
        "dividend_matrix_sha256": dividend_matrix_sha256,
        "accounting": "gross_cash_adjDividend_no_reinvestment",
        "split_event": "off",
        "event_contract_sha256": _dividend_events_sha256(event_contract),
        "consumed_all_columns_sha256": _consumed_dividend_events_sha256(events),
        "receivables_sha256": _dividend_receivables_sha256(actual_receivables),
        "consumed_event_rows": int(len(events)),
        "consumed_event_symbols": int(events["order_book_id"].nunique()),
        "entitled_event_rows": int(events["entitlement_shares"].gt(0).sum()),
        "entitlement_shares_total": int(events["entitlement_shares"].sum()),
        "expected_cash_total": float(events["expected_cash"].sum()),
        "paid_within_run_cash_total": float(payable["expected_cash"].sum()),
        "outstanding_after_run_cash_total": float(
            events.loc[~events["payable_date"].le(end), "expected_cash"].sum()
        ),
        "observed_paid_cash_total": float(observed_comparable.sum()),
        "payment_day_count": int(expected_daily.ne(0.0).sum()),
        "unexpected_cash_day_count": int(mismatched.sum()),
        "expected_receivable_rows": int(len(expected_receivables)),
        "observed_receivable_rows": int(len(actual_receivables)),
        "receivable_mismatch_count": int(receivable_bad.sum()),
        "terminal_expected_receivable": float(expected_receivable_axis.iloc[-1]),
        "terminal_observed_receivable": float(observed_receivable_axis.iloc[-1]),
        "cash_mismatches": mismatch_records,
        "receivable_mismatches": receivable_mismatches,
        "failure_reasons": failure_reasons,
        "gates": {
            "daily_cash_reconciled": "PASS" if not mismatch_records else "FAIL",
            "duplicate_event_zero": (
                "PASS"
                if "duplicate_consumed_event" not in failure_reasons
                else "FAIL"
            ),
            "daily_symbol_receivable_reconciled": (
                "PASS" if not receivable_mismatches else "FAIL"
            ),
            "daily_aggregate_receivable_reconciled": (
                "PASS"
                if "daily_aggregate_receivable_mismatch" not in failure_reasons
                else "FAIL"
            ),
            "dividend_reinvestment": "OFF",
            "split_event": "OFF",
        },
    }
    return {**payload, "identity_sha256": _identity_sha256(payload)}


def _require_dividend_audit_pass(audit: dict[str, Any]) -> None:
    if audit.get("status") != "PASS" or audit.get("failure_reasons"):
        raise UsExecutionInvariantError(
            "dividend cash gate FAIL: "
            f"reasons={audit.get('failure_reasons')}"
        )


def _run_us_single(spec: Any) -> tuple[str, pd.Series | None]:
    """在 worker 内执行 US 项目策略并保留完整成交证据。"""

    from quant_core.data.rqalpha_bridge import BacktestConstraints, DividendConfig
    from quant_core.matrix import MatrixAdapter
    from quant_core.strategy import RQAlphaPlusRunner

    global _LAST_US_RUN_ARTIFACTS
    if not _US_EXECUTION_POLICY or not re.fullmatch(
        r"[0-9a-f]{64}", _US_EXECUTION_POLICY_SHA256
    ):
        raise RuntimeError("worker 尚未加载 US execution policy")
    if not re.fullmatch(r"[0-9a-f]{64}", _US_DIVIDEND_MATRIX_SHA256):
        raise RuntimeError("worker 尚未加载 dividend matrix identity")
    schedule = [(pd.Timestamp(date), members) for date, members in spec.schedule]
    if not schedule:
        return str(spec.label), None
    strategy = UsFactorGroupPortfolio(
        schedule=schedule,
        target_gross=float(spec.target_gross),
        end_date=str(spec.end_date),
        execution_policy=_US_EXECUTION_POLICY,
    )
    runner = RQAlphaPlusRunner()
    result = runner.run(
        strategy,
        start_date=spec.start_date,
        end_date=spec.end_date,
        initial_cash=100_000_000.0,
        benchmark=None,
        universe=spec.universe,
        matching_type="current_bar",
        single_side_cost=SINGLE_SIDE_COST,
        use_flat_rate_cost=True,
        constraints=BacktestConstraints(
            dividend=DividendConfig(
                mode="matrix",
                matrix_name=FMP_DIVIDEND_EVENT,
            )
        ),
        dividend_reinvestment=False,
        stock_fields=dict(FMP_STOCK_FIELDS),
        index_fields=dict(DISABLED_INDEX_FIELDS),
        listed_date_mapping=dict(DISABLED_LISTED_DATE),
        stock_t1=False,
        log_level="error",
        matrix_root=spec.matrix_root,
        matrix_preload=spec.matrix_preload,
        callback_exception_types=(UsExecutionInvariantError,),
        extra_mods={
            "sys_accounts": {
                "auto_switch_order_value": False,
                "cash_return_by_stock_delisted": False,
            }
        },
    )
    nav = result.nav.nav.dropna().astype(float)
    nav.index = pd.to_datetime(nav.index)
    events = pd.DataFrame(
        strategy.execution_events,
        columns=UsFactorGroupPortfolio._EVENT_COLUMNS,
    )
    trades = result.trades.copy()
    positions = result.positions.copy()
    portfolio = _portfolio_with_cash_observations(
        result.portfolio,
        strategy.cash_observations,
    )
    dividend_receivables = _normalized_dividend_receivables(
        pd.DataFrame(
            strategy.dividend_receivable_observations,
            columns=("date", "order_book_id", "observed_receivable"),
        )
    )
    adapter = MatrixAdapter(spec.matrix_root)
    calendar = adapter.get_matrix(FMP_CALENDAR, warn_stale=False)
    calendar_dates = pd.DatetimeIndex(pd.to_datetime(calendar.index)).normalize()
    dividend_events = _validated_dividend_events(
        adapter.get_matrix(FMP_DIVIDEND_EVENT, warn_stale=False),
        calendar_dates=calendar_dates,
    )
    consumed_dividend_events = _compute_consumed_dividend_events(
        events=dividend_events,
        positions=positions,
        universe=list(spec.universe),
        start_date=str(spec.start_date),
        end_date=str(spec.end_date),
    )
    consumed_event_contract_sha256 = _dividend_events_sha256(
        consumed_dividend_events.loc[:, DIVIDEND_EVENT_COLUMNS]
    )
    if (
        len(consumed_dividend_events) != _US_DIVIDEND_CONSUMER_ROWS
        or consumed_event_contract_sha256 != _US_DIVIDEND_CONSUMER_SHA256
    ):
        raise UsExecutionInvariantError(
            "task dividend consumer event 集与 preflight 漂移: "
            f"rows={len(consumed_dividend_events)}/{_US_DIVIDEND_CONSUMER_ROWS} "
            f"sha={consumed_event_contract_sha256}/{_US_DIVIDEND_CONSUMER_SHA256}"
        )
    dividend_audit = _build_dividend_audit(
        consumed_events=consumed_dividend_events,
        receivables=dividend_receivables,
        portfolio=portfolio,
        dividend_matrix_sha256=_US_DIVIDEND_MATRIX_SHA256,
        expected_end_date=str(spec.end_date),
    )
    trade_event_audit = _build_trade_event_audit(events=events, trades=trades)
    position_lifecycle_audit = _build_position_lifecycle_audit(
        nav=nav,
        trades=trades,
        positions=positions,
        execution_policy=_US_EXECUTION_POLICY,
        expected_end_date=str(spec.end_date),
        terminal_context_date=strategy.last_context_date,
        terminal_context_holdings=strategy.terminal_context_holdings,
        pending_liquidations=strategy.pending_liquidations,
        exit_triggered=strategy.exit_triggered,
        quantity_domain_blocked=strategy.quantity_domain_blocked,
    )
    audit = {
        "status": (
            "PASS"
            if trade_event_audit["status"]
            == position_lifecycle_audit["status"]
            == dividend_audit["status"]
            == "PASS"
            else "FAIL"
        ),
        "execution_policy_sha256": _US_EXECUTION_POLICY_SHA256,
        "dividend_matrix_sha256": _US_DIVIDEND_MATRIX_SHA256,
        "dividend_consumer_sha256": _US_DIVIDEND_CONSUMER_SHA256,
        "dividend_consumer_rows": _US_DIVIDEND_CONSUMER_ROWS,
        "execution_helper_sha256": _execution_helper_sha256(),
        "driver_sha256": _sha256_file(Path(__file__)),
        "position_lifecycle_audit_version": POSITION_LIFECYCLE_AUDIT_VERSION,
        "trade_event_audit_version": TRADE_EVENT_AUDIT_VERSION,
        "dividend_audit_version": DIVIDEND_AUDIT_VERSION,
        "position_lifecycle_audit_sha256": position_lifecycle_audit[
            "identity_sha256"
        ],
        "trade_event_audit": trade_event_audit,
        "trade_event_audit_sha256": trade_event_audit["identity_sha256"],
        "dividend_audit_sha256": dividend_audit["identity_sha256"],
        "round_lot": ROUND_LOT,
        "max_exact_shares": MAX_EXACT_SHARES,
        "single_side_cost": SINGLE_SIDE_COST,
        "order_api": "order_shares",
        "minimum_trade_volume": 1,
        "pending_liquidations": dict(
            sorted(strategy.pending_liquidations.items())
        ),
        "exit_triggered": sorted(strategy.exit_triggered),
        "quantity_domain_blocked": dict(
            sorted(strategy.quantity_domain_blocked.items())
        ),
        "terminal_context_date": strategy.last_context_date,
        "terminal_context_holdings": dict(
            sorted(strategy.terminal_context_holdings.items())
        ),
        "execution_event_rows": int(len(events)),
        "trade_rows": int(len(trades)),
        "position_rows": int(len(positions)),
        "portfolio_rows": int(len(portfolio)),
        "consumed_dividend_event_rows": int(len(consumed_dividend_events)),
        "dividend_receivable_rows": int(len(dividend_receivables)),
        "gross_dividend_cash_total": dividend_audit["expected_cash_total"],
        "dividend_reinvestment": False,
        "split_event": "off",
        "integer_trade_quantity_gate": "PASS",
        "trade_event_quantity_gate": "PASS",
        "proportional_cost_gate": "PASS",
        "no_stale_refund_gate": "PASS",
        "sys_accounts": {
            "auto_switch_order_value": False,
            "cash_return_by_stock_delisted": False,
        },
    }
    _LAST_US_RUN_ARTIFACTS = {
        "portfolio": portfolio,
        "trades": trades,
        "positions": positions,
        "execution_events": events,
        "consumed_dividend_events": consumed_dividend_events,
        "dividend_receivables": dividend_receivables,
        "execution_audit": audit,
        "position_lifecycle_audit": position_lifecycle_audit,
        "dividend_audit": dividend_audit,
    }
    _require_trade_event_pass(trade_event_audit)
    _require_position_lifecycle_pass(position_lifecycle_audit)
    _require_dividend_audit_pass(dividend_audit)
    if audit["pending_liquidations"]:
        raise UsExecutionInvariantError("成功结果仍含 pending_liquidations")
    return str(spec.label), nav


def _init_us_worker() -> None:
    """在每个一次性 spawn worker 内安装 US 数据/撮合覆盖。"""

    import quant_core.data.rqalpha_bridge.data_source as data_source_module
    import quant_core.data.rqalpha_bridge.field_mapping as field_mapping_module
    import quant_core.factor.rqalpha_group_backtest as group_module
    import quant_core.strategy.rqalpha_runner as runner_module
    from quant_core.data.rqalpha_bridge import BacktestConstraints, DividendConfig

    _load_worker_execution_policy()
    field_mapping_module.to_obid = _identity_symbol
    field_mapping_module.to_obids = _identity_symbols
    data_source_module.to_obid = _identity_symbol
    group_module.to_obid = _identity_symbol
    group_module.STOCK_FIELDS = dict(FMP_STOCK_FIELDS)
    group_module.LISTED_DATE_MAPPING = dict(DISABLED_LISTED_DATE)

    original_build = data_source_module.MatrixDataSource._build_stock_instrument

    def build_us_instrument(self: Any, order_book_id: str) -> Any:
        instrument = original_build(self, order_book_id)
        instrument.__dict__["round_lot"] = 1
        instrument.__dict__["exchange"] = "US"
        instrument.__dict__["trading_hours"] = "09:30-16:00"
        return instrument

    data_source_module.MatrixDataSource._build_stock_instrument = build_us_instrument

    original_run = runner_module.RQAlphaPlusRunner.run

    def run_us(self: Any, *args: Any, **kwargs: Any) -> Any:
        kwargs["stock_fields"] = dict(FMP_STOCK_FIELDS)
        kwargs["index_fields"] = dict(DISABLED_INDEX_FIELDS)
        kwargs["listed_date_mapping"] = dict(DISABLED_LISTED_DATE)
        kwargs["matching_type"] = "current_bar"
        kwargs["stock_t1"] = False
        kwargs["single_side_cost"] = SINGLE_SIDE_COST
        kwargs["use_flat_rate_cost"] = True
        kwargs["constraints"] = BacktestConstraints(
            dividend=DividendConfig(
                mode="matrix",
                matrix_name=FMP_DIVIDEND_EVENT,
            )
        )
        kwargs["dividend_reinvestment"] = False
        extra_mods = {
            key: dict(value) for key, value in (kwargs.get("extra_mods") or {}).items()
        }
        extra_mods.setdefault("sys_accounts", {}).update(
            {
                "auto_switch_order_value": False,
                "cash_return_by_stock_delisted": False,
            }
        )
        kwargs["extra_mods"] = extra_mods
        return original_run(self, *args, **kwargs)

    runner_module.RQAlphaPlusRunner.run = run_us


def _task_spec_sha256(spec: Any) -> str:
    if not re.fullmatch(r"[0-9a-f]{64}", _US_EXECUTION_POLICY_SHA256):
        raise RuntimeError("task spec 缺 US execution policy SHA")
    if not re.fullmatch(r"[0-9a-f]{64}", _US_DIVIDEND_MATRIX_SHA256):
        raise RuntimeError("task spec 缺 dividend matrix SHA")
    if (
        not re.fullmatch(r"[0-9a-f]{64}", _US_DIVIDEND_CONSUMER_SHA256)
        or _US_DIVIDEND_CONSUMER_ROWS < 0
    ):
        raise RuntimeError("task spec 缺 dividend consumer identity")
    digest = hashlib.sha256()
    digest.update(GROUP_TASK_CONTRACT_VERSION.encode("ascii"))
    digest.update(_sha256_file(Path(__file__)).encode("ascii") + b"\0")
    digest.update(POSITION_LIFECYCLE_AUDIT_VERSION.encode("ascii") + b"\0")
    digest.update(TRADE_EVENT_AUDIT_VERSION.encode("ascii") + b"\0")
    digest.update(DIVIDEND_AUDIT_VERSION.encode("ascii") + b"\0")
    digest.update(_US_EXECUTION_POLICY_SHA256.encode("ascii") + b"\0")
    digest.update(_US_DIVIDEND_MATRIX_SHA256.encode("ascii") + b"\0")
    digest.update(_US_DIVIDEND_CONSUMER_SHA256.encode("ascii") + b"\0")
    digest.update(str(_US_DIVIDEND_CONSUMER_ROWS).encode("ascii") + b"\0")
    digest.update(_execution_helper_sha256().encode("ascii") + b"\0")
    for value in (
        spec.label,
        spec.start_date,
        spec.end_date,
        spec.matrix_root or "",
        str(spec.target_gross),
        str(bool(spec.use_running_total_optimization)),
    ):
        digest.update(str(value).encode("utf-8") + b"\0")
    for symbol in spec.universe:
        digest.update(str(symbol).encode("utf-8") + b"\0")
    for date_text, members in spec.schedule:
        digest.update(str(date_text).encode("ascii") + b"\0")
        for symbol in members:
            digest.update(str(symbol).encode("utf-8") + b"\0")
        digest.update(b"\xff")
    if spec.matrix_preload is not None:
        digest.update(_canonical_json(spec.matrix_preload))
    return digest.hexdigest()


def _task_paths(root: Path, label: str) -> tuple[Path, dict[str, Path], Path]:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", label):
        raise ValueError(f"RQAlpha task label 非法: {label!r}")
    task_dir = root / label
    return (
        task_dir,
        {name: task_dir / name for name in TASK_ARTIFACT_FILENAMES},
        task_dir / "_SUCCESS.json",
    )


def _validate_task_artifacts(
    *,
    artifact_paths: dict[str, Path],
    marker: dict[str, Any],
    expected_spec_sha256: str | None = None,
    expected_policy_sha256: str | None = None,
    expected_dividend_sha256: str | None = None,
    expected_dividend_consumer_sha256: str | None = None,
    expected_dividend_consumer_rows: int | None = None,
    expected_helper_sha256: str | None = None,
    expected_end_date: str | None = None,
) -> pd.Series:
    if marker.get("status") != "PASS":
        raise ValueError("task marker status 非 PASS")
    if marker.get("group_task_contract_version") != GROUP_TASK_CONTRACT_VERSION:
        raise ValueError("task marker group task contract version 漂移")
    if marker.get("driver_sha256") != _sha256_file(Path(__file__)):
        raise ValueError("task marker driver SHA 漂移")
    if (
        marker.get("position_lifecycle_audit_version")
        != POSITION_LIFECYCLE_AUDIT_VERSION
    ):
        raise ValueError("task marker position lifecycle audit version 漂移")
    if marker.get("trade_event_audit_version") != TRADE_EVENT_AUDIT_VERSION:
        raise ValueError("task marker trade/event audit version 漂移")
    if marker.get("dividend_audit_version") != DIVIDEND_AUDIT_VERSION:
        raise ValueError("task marker dividend audit version 漂移")
    if expected_spec_sha256 is not None and marker.get("spec_sha256") != expected_spec_sha256:
        raise ValueError("task marker spec_sha256 漂移")
    if (
        expected_policy_sha256 is not None
        and marker.get("execution_policy_sha256") != expected_policy_sha256
    ):
        raise ValueError("task marker execution policy SHA 漂移")
    if (
        expected_helper_sha256 is not None
        and marker.get("execution_helper_sha256") != expected_helper_sha256
    ):
        raise ValueError("task marker execution helper SHA 漂移")
    if (
        expected_dividend_sha256 is not None
        and marker.get("dividend_matrix_sha256") != expected_dividend_sha256
    ):
        raise ValueError("task marker dividend matrix SHA 漂移")
    if (
        expected_dividend_consumer_sha256 is not None
        and marker.get("dividend_consumer_sha256")
        != expected_dividend_consumer_sha256
    ):
        raise ValueError("task marker dividend consumer SHA 漂移")
    if (
        expected_dividend_consumer_rows is not None
        and marker.get("dividend_consumer_rows")
        != expected_dividend_consumer_rows
    ):
        raise ValueError("task marker dividend consumer rows 漂移")
    marker_end = str(marker.get("expected_end_date", ""))
    if expected_end_date is not None:
        normalized_expected_end = pd.Timestamp(expected_end_date).strftime("%Y-%m-%d")
        if marker_end != normalized_expected_end:
            raise ValueError("task marker expected_end_date 漂移")
    elif not re.fullmatch(r"\d{4}-\d{2}-\d{2}", marker_end):
        raise ValueError("task marker expected_end_date 非法")
    recorded_sha = marker.get("artifact_sha256")
    if not isinstance(recorded_sha, dict) or set(recorded_sha) != set(
        TASK_ARTIFACT_FILENAMES
    ):
        raise ValueError("task marker artifact_sha256 集合漂移")
    for name, path in artifact_paths.items():
        if not path.is_file():
            raise FileNotFoundError(f"task artifact 缺失: {path}")
        if recorded_sha.get(name) != _sha256_file(path):
            raise ValueError(f"task artifact SHA 漂移: {path}")

    nav_frame = pd.read_parquet(artifact_paths["nav.parquet"])
    if list(nav_frame.columns) != ["nav"] or nav_frame.empty:
        raise ValueError("task NAV 契约非法")
    nav = nav_frame["nav"].astype(float)
    nav.index = pd.to_datetime(nav.index, errors="raise")
    if (
        nav.index.has_duplicates
        or not nav.index.is_monotonic_increasing
        or not np.isfinite(nav.to_numpy()).all()
    ):
        raise ValueError("task NAV 日期轴/数值非法")

    trades = pd.read_parquet(artifact_paths["trades.parquet"])
    positions = pd.read_parquet(artifact_paths["positions.parquet"])
    portfolio = pd.read_parquet(artifact_paths["portfolio.parquet"])
    execution_events = pd.read_parquet(
        artifact_paths["execution_events.parquet"]
    )
    consumed_dividend_events = pd.read_parquet(
        artifact_paths["consumed_dividend_events.parquet"]
    )
    dividend_receivables = pd.read_parquet(
        artifact_paths["dividend_receivables.parquet"]
    )
    for name, frame in (
        ("portfolio.parquet", portfolio),
        ("trades.parquet", trades),
        ("positions.parquet", positions),
        ("execution_events.parquet", execution_events),
        ("consumed_dividend_events.parquet", consumed_dividend_events),
        ("dividend_receivables.parquet", dividend_receivables),
    ):
        if not isinstance(frame, pd.DataFrame):
            raise TypeError(f"task parquet 契约非法: {name}")
    audit = _read_json(artifact_paths["execution_audit.json"])
    if audit.get("status") != "PASS":
        raise ValueError("task execution_audit 非 PASS")
    if audit.get("execution_policy_sha256") != marker.get(
        "execution_policy_sha256"
    ):
        raise ValueError("task execution_audit policy SHA 漂移")
    if audit.get("execution_helper_sha256") != marker.get(
        "execution_helper_sha256"
    ):
        raise ValueError("task execution_audit helper SHA 漂移")
    if audit.get("driver_sha256") != marker.get("driver_sha256"):
        raise ValueError("task execution_audit driver SHA 漂移")
    if (
        audit.get("position_lifecycle_audit_version")
        != POSITION_LIFECYCLE_AUDIT_VERSION
        or audit.get("trade_event_audit_version") != TRADE_EVENT_AUDIT_VERSION
        or audit.get("dividend_audit_version") != DIVIDEND_AUDIT_VERSION
    ):
        raise ValueError("task execution_audit version 漂移")
    if audit.get("pending_liquidations"):
        raise ValueError("task execution_audit 仍含 pending_liquidations")
    quantity_domain_blocked = audit.get("quantity_domain_blocked")
    if not isinstance(quantity_domain_blocked, dict):
        raise ValueError(
            "task execution_audit quantity_domain_blocked lineage 缺失或非法"
        )

    recomputed_trade_event_audit = _build_trade_event_audit(
        events=execution_events,
        trades=trades,
    )
    if audit.get("trade_event_audit") != recomputed_trade_event_audit:
        raise ValueError("task trade/event audit 独立复算漂移")
    if audit.get("trade_event_audit_sha256") != recomputed_trade_event_audit.get(
        "identity_sha256"
    ):
        raise ValueError("task trade/event audit SHA 漂移")
    _require_trade_event_pass(recomputed_trade_event_audit)

    if not _US_EXECUTION_POLICY:
        raise ValueError("task artifact 复验缺 execution policy")
    policy = _validated_execution_policy(_US_EXECUTION_POLICY)
    if policy["identity_sha256"] != marker.get("execution_policy_sha256"):
        raise ValueError("task artifact 复验 policy 内容 SHA 漂移")
    recorded_position_audit = _read_json(
        artifact_paths["position_lifecycle_audit.json"]
    )
    recorded_quantity_domain_blocked = recorded_position_audit.get(
        "quantity_domain_blocked"
    )
    if (
        not isinstance(recorded_quantity_domain_blocked, dict)
        or quantity_domain_blocked != recorded_quantity_domain_blocked
    ):
        raise ValueError(
            "task execution/position quantity_domain_blocked lineage 漂移"
        )
    recomputed_position_audit = _build_position_lifecycle_audit(
        nav=nav,
        trades=trades,
        positions=positions,
        execution_policy=policy,
        expected_end_date=marker_end,
        terminal_context_date=audit.get("terminal_context_date"),
        terminal_context_holdings=audit.get("terminal_context_holdings"),
        pending_liquidations=audit.get("pending_liquidations"),
        exit_triggered=audit.get("exit_triggered"),
        quantity_domain_blocked=quantity_domain_blocked,
    )
    if recorded_position_audit != recomputed_position_audit:
        raise ValueError("task position_lifecycle_audit 独立复算漂移")
    if audit.get("position_lifecycle_audit_sha256") != recorded_position_audit.get(
        "identity_sha256"
    ):
        raise ValueError("task execution/position lifecycle audit SHA 漂移")
    if recorded_position_audit.get("status") != "PASS":
        raise ValueError("task position_lifecycle_audit 非 PASS")
    _require_position_lifecycle_pass(recorded_position_audit)
    if audit.get("dividend_matrix_sha256") != marker.get(
        "dividend_matrix_sha256"
    ):
        raise ValueError("task execution/dividend matrix SHA 漂移")
    if (
        audit.get("dividend_consumer_sha256")
        != marker.get("dividend_consumer_sha256")
        or audit.get("dividend_consumer_rows")
        != marker.get("dividend_consumer_rows")
    ):
        raise ValueError("task execution/dividend consumer identity 漂移")
    if list(consumed_dividend_events.columns) != list(DIVIDEND_CONSUMED_COLUMNS):
        raise ValueError("task consumed_dividend_events 契约漂移")
    base_events = consumed_dividend_events.loc[:, DIVIDEND_EVENT_COLUMNS]
    if marker.get("dividend_consumer_rows") != len(base_events):
        raise ValueError("task consumed dividend event rows 与 marker 漂移")
    if marker.get("dividend_consumer_sha256") != _dividend_events_sha256(
        base_events
    ):
        raise ValueError("task consumed dividend event SHA 与 marker 漂移")
    recomputed_consumed = _compute_consumed_dividend_events(
        events=base_events,
        positions=positions,
        universe=sorted(base_events["order_book_id"].astype(str).unique()),
        start_date=str(base_events["ex_dividend_date"].min())
        if not base_events.empty
        else marker.get("nav_start"),
        end_date=marker_end,
    )
    if not base_events.empty:
        pd.testing.assert_frame_equal(
            consumed_dividend_events.reset_index(drop=True),
            recomputed_consumed.reset_index(drop=True),
            check_dtype=False,
            check_exact=True,
        )
    elif not recomputed_consumed.empty:
        raise ValueError("task 空 dividend event 独立复算漂移")
    recorded_dividend_audit = _read_json(
        artifact_paths["dividend_audit.json"]
    )
    recomputed_dividend_audit = _build_dividend_audit(
        consumed_events=consumed_dividend_events,
        receivables=dividend_receivables,
        portfolio=portfolio,
        dividend_matrix_sha256=str(marker.get("dividend_matrix_sha256", "")),
        expected_end_date=marker_end,
    )
    if recorded_dividend_audit != recomputed_dividend_audit:
        raise ValueError("task dividend_audit 独立复算漂移")
    if audit.get("dividend_audit_sha256") != recorded_dividend_audit.get(
        "identity_sha256"
    ):
        raise ValueError("task execution/dividend audit SHA 漂移")
    _require_dividend_audit_pass(recorded_dividend_audit)
    return nav


def _run_single_with_marker(spec: Any) -> tuple[str, pd.Series | None]:
    """一次性 worker 任务：六类证据全部落盘后才提交成功 marker。"""

    global _LAST_US_RUN_ARTIFACTS

    root_raw = os.environ.get("US_ABCM_BACKTEST_TASK_ROOT")
    if not root_raw:
        raise RuntimeError("缺 US_ABCM_BACKTEST_TASK_ROOT")
    root = Path(root_raw)
    task_dir, artifact_paths, success_path = _task_paths(root, str(spec.label))
    task_dir.mkdir(parents=True, exist_ok=True)
    spec_sha = _task_spec_sha256(spec)
    helper_sha = _execution_helper_sha256()
    driver_sha = _sha256_file(Path(__file__))

    if success_path.is_file():
        success = _read_json(success_path)
        nav = _validate_task_artifacts(
            artifact_paths=artifact_paths,
            marker=success,
            expected_spec_sha256=spec_sha,
            expected_policy_sha256=_US_EXECUTION_POLICY_SHA256,
            expected_dividend_sha256=_US_DIVIDEND_MATRIX_SHA256,
            expected_dividend_consumer_sha256=_US_DIVIDEND_CONSUMER_SHA256,
            expected_dividend_consumer_rows=_US_DIVIDEND_CONSUMER_ROWS,
            expected_helper_sha256=helper_sha,
            expected_end_date=str(spec.end_date),
        )
        return str(spec.label), nav

    existing_evidence = sorted(str(path) for path in task_dir.iterdir())
    if existing_evidence:
        raise RuntimeError(
            "发现无完成 marker 的既有 task 证据，拒绝覆盖；"
            f"请使用新 run_dir: {existing_evidence}"
        )

    running_path = task_dir / "_RUNNING.json"
    _atomic_json(
        running_path,
        {
            "status": "RUNNING",
            "label": str(spec.label),
            "pid": os.getpid(),
            "started_at_utc": _utc_now(),
            "spec_sha256": spec_sha,
            "execution_helper_sha256": helper_sha,
            "dividend_matrix_sha256": _US_DIVIDEND_MATRIX_SHA256,
            "dividend_consumer_sha256": _US_DIVIDEND_CONSUMER_SHA256,
            "dividend_consumer_rows": _US_DIVIDEND_CONSUMER_ROWS,
            "driver_sha256": driver_sha,
            "position_lifecycle_audit_version": POSITION_LIFECYCLE_AUDIT_VERSION,
            "trade_event_audit_version": TRADE_EVENT_AUDIT_VERSION,
            "dividend_audit_version": DIVIDEND_AUDIT_VERSION,
            "schedule_points": int(len(spec.schedule)),
            "universe_size": int(len(spec.universe)),
        },
    )
    try:
        _LAST_US_RUN_ARTIFACTS = None
        returned_label, nav = _run_us_single(spec)
        if returned_label != spec.label or nav is None or nav.empty:
            raise RuntimeError(
                f"RQAlpha task 失败或空 NAV: expected={spec.label!r} "
                f"actual={returned_label!r}"
            )
        nav = nav.astype(float).sort_index()
        if nav.index.has_duplicates or not nav.index.is_monotonic_increasing:
            raise ValueError(f"task NAV 日期轴非法: {spec.label}")
        if not np.isfinite(nav.to_numpy()).all():
            raise ValueError(f"task NAV 含非有限值: {spec.label}")
        if not isinstance(_LAST_US_RUN_ARTIFACTS, dict):
            raise RuntimeError("US worker 未返回成交/持仓/执行审计证据")
        expected_keys = {
            "portfolio",
            "trades",
            "positions",
            "execution_events",
            "consumed_dividend_events",
            "dividend_receivables",
            "execution_audit",
            "position_lifecycle_audit",
            "dividend_audit",
        }
        if set(_LAST_US_RUN_ARTIFACTS) != expected_keys:
            raise RuntimeError("US worker artifact 集合漂移")

        _atomic_parquet(artifact_paths["nav.parquet"], nav.to_frame(name="nav"))
        _atomic_parquet(
            artifact_paths["portfolio.parquet"],
            _LAST_US_RUN_ARTIFACTS["portfolio"],
        )
        _atomic_parquet(
            artifact_paths["trades.parquet"],
            _LAST_US_RUN_ARTIFACTS["trades"],
        )
        _atomic_parquet(
            artifact_paths["positions.parquet"],
            _LAST_US_RUN_ARTIFACTS["positions"],
        )
        _atomic_parquet(
            artifact_paths["execution_events.parquet"],
            _LAST_US_RUN_ARTIFACTS["execution_events"],
        )
        _atomic_parquet(
            artifact_paths["consumed_dividend_events.parquet"],
            _LAST_US_RUN_ARTIFACTS["consumed_dividend_events"],
        )
        _atomic_parquet(
            artifact_paths["dividend_receivables.parquet"],
            _LAST_US_RUN_ARTIFACTS["dividend_receivables"],
        )
        execution_audit = {
            **_LAST_US_RUN_ARTIFACTS["execution_audit"],
            "label": str(spec.label),
            "spec_sha256": spec_sha,
            "execution_helper_sha256": helper_sha,
            "driver_sha256": driver_sha,
            "position_lifecycle_audit_version": POSITION_LIFECYCLE_AUDIT_VERSION,
            "trade_event_audit_version": TRADE_EVENT_AUDIT_VERSION,
            "dividend_audit_version": DIVIDEND_AUDIT_VERSION,
        }
        _atomic_json(
            artifact_paths["execution_audit.json"],
            execution_audit,
        )
        _atomic_json(
            artifact_paths["position_lifecycle_audit.json"],
            _LAST_US_RUN_ARTIFACTS["position_lifecycle_audit"],
        )
        _atomic_json(
            artifact_paths["dividend_audit.json"],
            _LAST_US_RUN_ARTIFACTS["dividend_audit"],
        )
        artifact_sha256 = {
            name: _sha256_file(path) for name, path in artifact_paths.items()
        }
        success = {
            "status": "PASS",
            "label": str(spec.label),
            "completed_at_utc": _utc_now(),
            "group_task_contract_version": GROUP_TASK_CONTRACT_VERSION,
            "spec_sha256": spec_sha,
            "execution_policy_sha256": _US_EXECUTION_POLICY_SHA256,
            "dividend_matrix_sha256": _US_DIVIDEND_MATRIX_SHA256,
            "dividend_consumer_sha256": _US_DIVIDEND_CONSUMER_SHA256,
            "dividend_consumer_rows": _US_DIVIDEND_CONSUMER_ROWS,
            "execution_helper_sha256": helper_sha,
            "driver_sha256": driver_sha,
            "position_lifecycle_audit_version": POSITION_LIFECYCLE_AUDIT_VERSION,
            "trade_event_audit_version": TRADE_EVENT_AUDIT_VERSION,
            "dividend_audit_version": DIVIDEND_AUDIT_VERSION,
            "artifact_sha256": artifact_sha256,
            "nav_rows": int(len(nav)),
            "nav_start": pd.Timestamp(nav.index[0]).strftime("%Y-%m-%d"),
            "nav_end": pd.Timestamp(nav.index[-1]).strftime("%Y-%m-%d"),
            "expected_end_date": pd.Timestamp(spec.end_date).strftime("%Y-%m-%d"),
            "schedule_points": int(len(spec.schedule)),
            "universe_size": int(len(spec.universe)),
        }
        _validate_task_artifacts(
            artifact_paths=artifact_paths,
            marker=success,
            expected_spec_sha256=spec_sha,
            expected_policy_sha256=_US_EXECUTION_POLICY_SHA256,
            expected_dividend_sha256=_US_DIVIDEND_MATRIX_SHA256,
            expected_dividend_consumer_sha256=_US_DIVIDEND_CONSUMER_SHA256,
            expected_dividend_consumer_rows=_US_DIVIDEND_CONSUMER_ROWS,
            expected_helper_sha256=helper_sha,
            expected_end_date=str(spec.end_date),
        )
        _atomic_json(running_path, {**success, "status": "COMPLETED"})
        _atomic_json(success_path, success)
        return str(returned_label), nav
    except BaseException as exc:
        failure_path = task_dir / (
            f"_FAILED.{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}.{os.getpid()}.json"
        )
        failure = {
            "status": "FAILED",
            "label": str(spec.label),
            "failed_at_utc": _utc_now(),
            "spec_sha256": spec_sha,
            "execution_helper_sha256": helper_sha,
            "dividend_matrix_sha256": _US_DIVIDEND_MATRIX_SHA256,
            "dividend_consumer_sha256": _US_DIVIDEND_CONSUMER_SHA256,
            "dividend_consumer_rows": _US_DIVIDEND_CONSUMER_ROWS,
            "driver_sha256": driver_sha,
            "position_lifecycle_audit_version": POSITION_LIFECYCLE_AUDIT_VERSION,
            "trade_event_audit_version": TRADE_EVENT_AUDIT_VERSION,
            "dividend_audit_version": DIVIDEND_AUDIT_VERSION,
            "error_type": type(exc).__name__,
            "error": str(exc),
            "traceback": traceback.format_exc(),
        }
        if isinstance(_LAST_US_RUN_ARTIFACTS, dict):
            position_failure_audit = _LAST_US_RUN_ARTIFACTS.get(
                "position_lifecycle_audit"
            )
            if isinstance(position_failure_audit, dict):
                failure["position_lifecycle_audit"] = position_failure_audit
            execution_failure_audit = _LAST_US_RUN_ARTIFACTS.get("execution_audit")
            if isinstance(execution_failure_audit, dict) and isinstance(
                execution_failure_audit.get("trade_event_audit"), dict
            ):
                failure["trade_event_audit"] = execution_failure_audit[
                    "trade_event_audit"
                ]
            dividend_failure_audit = _LAST_US_RUN_ARTIFACTS.get(
                "dividend_audit"
            )
            if isinstance(dividend_failure_audit, dict):
                failure["dividend_audit"] = dividend_failure_audit
        _atomic_json(failure_path, failure)
        _atomic_json(running_path, failure)
        raise


@contextlib.contextmanager
def _patched_us_group_runtime(symbols: pd.Index) -> Iterator[None]:
    """只在 coordinator 当前调用域替换 ticker 判定与 worker 入口。"""

    import quant_core.factor.rqalpha_group_backtest as group_module

    global _ALLOWED_SYMBOLS
    previous_symbols = _ALLOWED_SYMBOLS
    saved = {
        "is_valid_stock": group_module._is_valid_stock,
        "to_obid": group_module.to_obid,
        "run_single": group_module._run_single,
    }
    _ALLOWED_SYMBOLS = frozenset(str(value) for value in symbols)
    group_module._is_valid_stock = _us_is_valid_stock
    group_module.to_obid = _identity_symbol
    group_module._run_single = _run_single_with_marker
    try:
        yield
    finally:
        group_module._is_valid_stock = saved["is_valid_stock"]
        group_module.to_obid = saved["to_obid"]
        group_module._run_single = saved["run_single"]
        _ALLOWED_SYMBOLS = previous_symbols


@contextlib.contextmanager
def _patched_us_analysis_calendar(calendar: pd.Index) -> Iterator[None]:
    """让标准分析器在本调用域使用已预检的 FMP US session 轴。"""

    import quant_core.factor.backtest as backtest_module

    original = backtest_module._standard_calendar_index
    us_calendar = pd.DatetimeIndex(pd.to_datetime(calendar)).normalize()
    if us_calendar.has_duplicates or not us_calendar.is_monotonic_increasing:
        raise ValueError("US analysis calendar 重复或非单调")

    def standard_calendar_index(
        field_names: Any,
        *,
        data_loader: Any | None = None,
        start: Any | None = None,
        end: Any | None = None,
        fallback_index: pd.Index | None = None,
    ) -> pd.DatetimeIndex:
        names = [str(name) for name in field_names if name]
        if any(name.startswith("fmp_us_") for name in names):
            selected = us_calendar
            if start is not None:
                selected = selected[selected >= pd.Timestamp(start).normalize()]
            if end is not None:
                selected = selected[selected <= pd.Timestamp(end).normalize()]
            return pd.DatetimeIndex(selected, name="date")
        return original(
            field_names,
            data_loader=data_loader,
            start=start,
            end=end,
            fallback_index=fallback_index,
        )

    backtest_module._standard_calendar_index = standard_calendar_index
    try:
        yield
    finally:
        backtest_module._standard_calendar_index = original


def backtest_params(mode: str, benchmark_symbol: str) -> Any:
    from quant_core.factor.backtest import FactorScoreBacktestParams

    if mode == "monthly":
        rebalance_mode, period = "month_end", 20
    elif mode == "weekly":
        rebalance_mode, period = "week_end", 5
    else:
        raise ValueError(f"未知 mode: {mode}")
    allowed_benchmarks = {spec["symbol"] for spec in BENCHMARK_SPECS}
    if benchmark_symbol not in allowed_benchmarks:
        raise ValueError(f"未知 benchmark: {benchmark_symbol!r}")
    return FactorScoreBacktestParams(
        rebalance_mode=rebalance_mode,
        rebalance_period=period,
        benchmark=benchmark_symbol,
        benchmark_field=FMP_BENCHMARK_CLOSE,
        n_groups=20,
        universe=None,
        start=START_DATE,
        end=END_DATE,
        entry_lag=1,
        fuzzy_rebalance_start=False,
        direction="high",
        winsorize_sigma=None,
        standardize="rank_pct",
        neutralize_industry=False,
        neutralize_size=False,
        industry_scheme=None,
        industry_field=None,
        size_field=None,
        min_listing_days=None,
        exclude_st=False,
        exclude_suspended=False,
        exclude_untradeable=False,
        close_field=str(FMP_STOCK_FIELDS["close"]),
        adj_factor_field=None,
        tradeable_field=None,
        st_field=None,
        suspended_field=None,
        listed_date_field=None,
        long_methods=("group_top",),
        require_universe_preprocess=False,
    )


def _mode_identity(
    *,
    mode: str,
    params: Any,
    benchmark_spec: dict[str, str],
    formal_identity: dict[str, Any],
    matrix_identity: dict[str, Any],
) -> dict[str, Any]:
    params_payload = _json_safe(params.to_dict())
    benchmark_symbol = benchmark_spec["symbol"]
    benchmark_view = matrix_identity["benchmark_consumer_view"]["views"][
        benchmark_symbol
    ]
    payload = {
        "contract_version": OUTPUT_CONTRACT_VERSION,
        "group_task_contract_version": GROUP_TASK_CONTRACT_VERSION,
        "backtest_variant": BACKTEST_VARIANT,
        "non_pit": True,
        "oracle_lead_sessions": ORACLE_LEAD_SESSIONS,
        "oracle_last_legal_enabled": True,
        "mode": mode,
        "factor_code": FACTOR_CODE,
        "benchmark": {
            **benchmark_spec,
            "benchmark_field": FMP_BENCHMARK_CLOSE,
            "consumer_view": benchmark_view,
        },
        "formal": formal_identity,
        "matrices": matrix_identity,
        "params": params_payload,
        "fmp_stock_fields": FMP_STOCK_FIELDS,
        "listed_date_mapping": DISABLED_LISTED_DATE,
        "execution_policy_sha256": matrix_identity["execution_policy"][
            "identity_sha256"
        ],
        "dividend": {
            "matrix_name": FMP_DIVIDEND_EVENT,
            "matrix_storage_sha256": matrix_identity[FMP_DIVIDEND_EVENT][
                "storage_sha256"
            ],
            "consumer_view": matrix_identity["dividend_consumer_view"],
            "accounting": "gross_cash_adjDividend_no_reinvestment",
            "reinvestment": False,
            "split_event": "off",
        },
        "execution_helper_sha256": _execution_helper_sha256(),
        "round_lot": ROUND_LOT,
        "order_api": "order_shares",
        "stock_t1": False,
        "single_side_cost": SINGLE_SIDE_COST,
        "minimum_trade_volume": 1,
        "task_artifacts": list(TASK_ARTIFACT_FILENAMES),
        "sys_accounts": {
            "auto_switch_order_value": False,
            "cash_return_by_stock_delisted": False,
        },
        "driver_sha256": _sha256_file(Path(__file__)),
        "spec_sha256": _sha256_file(SPEC_PATH),
    }
    return {**payload, "identity_sha256": _identity_sha256(payload)}


def _write_sidecars(
    output_dir: Path,
    *,
    mode: str,
    benchmark_spec: dict[str, str],
    output: Any,
    raw_score: pd.DataFrame,
    formal_identity: dict[str, Any],
    matrix_identity: dict[str, Any],
    preprocess_lineage: dict[str, Any],
) -> None:
    from quant_core.factor.leakage_audit import audit_factor_timing

    runtime_inputs = {
        "backtest_variant": BACKTEST_VARIANT,
        "non_pit": True,
        "oracle_lead_sessions": ORACLE_LEAD_SESSIONS,
        "oracle_last_legal_enabled": True,
        "training_mode": "inference_only",
        "runtime_env": "aliyuncs_ecs_cpu",
        "factor_code": FACTOR_CODE,
        "backtest_mode": mode,
        "benchmark": {
            **benchmark_spec,
            "benchmark_field": FMP_BENCHMARK_CLOSE,
            "consumer_view": matrix_identity["benchmark_consumer_view"]["views"][
                benchmark_spec["symbol"]
            ],
        },
        "artifact_inputs": {
            "formal": formal_identity,
        },
        "matrix_inputs": matrix_identity,
        "execution": {
            "stock_fields": FMP_STOCK_FIELDS,
            "listed_date_mapping": DISABLED_LISTED_DATE,
            "lifecycle_fields": list(FMP_EXECUTION_POLICY_FIELDS),
            "execution_policy_sha256": matrix_identity["execution_policy"][
                "identity_sha256"
            ],
            "dividend": {
                "matrix_name": FMP_DIVIDEND_EVENT,
                "matrix_storage_sha256": matrix_identity[FMP_DIVIDEND_EVENT][
                    "storage_sha256"
                ],
                "accounting": "gross_cash_adjDividend_no_reinvestment",
                "reinvestment": False,
                "split_event": "off",
            },
            "execution_helper_sha256": _execution_helper_sha256(),
            "round_lot": ROUND_LOT,
            "order_api": "order_shares",
            "stock_t1": False,
            "entry_lag": 1,
            "single_side_cost": SINGLE_SIDE_COST,
            "minimum_trade_volume": 1,
            "sys_accounts": {
                "auto_switch_order_value": False,
                "cash_return_by_stock_delisted": False,
            },
        },
    }
    _atomic_json(output_dir / "runtime_inputs.json", runtime_inputs)
    _atomic_json(output_dir / "preprocess_lineage.json", preprocess_lineage)

    coverage = output.coverage
    if coverage.empty:
        raise ValueError(f"{mode} coverage 为空")
    _atomic_parquet(output_dir / "coverage_series.parquet", coverage)

    leakage = audit_factor_timing(
        raw_score,
        {},
        entry_lag=int(output.params.entry_lag),
        factor_dir=str(output_dir),
    ).to_dict()
    leakage.setdefault("metadata", {})["rebalance_period"] = int(
        output.params.main_rebalance_period()
    )
    _atomic_json(output_dir / "leakage_audit.json", leakage)

    summary_records = output.summary.reset_index().to_dict("records")
    yearly_records = output.summary_by_year.reset_index().to_dict("records")
    quick_check = {
        "ok": leakage.get("status") != "FAIL",
        "metadata": {
            "backtest_variant": BACKTEST_VARIANT,
            "non_pit": True,
            "factor_code": FACTOR_CODE,
            "factor_name": FACTOR_NAME,
            "category": "other",
            "version": FACTOR_VERSION,
            "market": "US_STOCK",
            "frequency": "D",
            "author": "panyue",
            "description": (
                "US ABCM r2 r3-server-aligned formal factor; "
                "NON_PIT FMP delistedDate + last-legal oracle backtest; "
                "gross cash dividend total-return accounting"
            ),
        },
        "params": output.params.to_dict(),
        "summary": {
            "records": summary_records,
            "avg_window_ic": {
                f"{output.params.main_rebalance_period()}d": (
                    summary_records[0].get("ic") if summary_records else None
                )
            },
            "icir_window": {
                f"{output.params.main_rebalance_period()}d": (
                    summary_records[0].get("icir") if summary_records else None
                )
            },
            "annualized_icir": {
                f"{output.params.main_rebalance_period()}d": (
                    summary_records[0].get("icir") if summary_records else None
                )
            },
        },
        "statistics": {
            "coverage_rows": int(len(output.coverage)),
            "monotonicity": output.group_summary.reset_index().to_dict("records"),
        },
        "ic": {
            "columns": list(output.ic_series.columns),
            "rows": int(len(output.ic_series)),
        },
        "returns": {
            "long_nav_rows": int(len(output.long_nav)),
            "columns": list(output.long_nav.columns),
        },
        "performance": {"by_year": yearly_records},
        "checks": {
            "suspect": False,
            "suspect_breaches": [],
            "leakage_audit_status": leakage.get("status"),
            "leakage_findings": leakage.get("findings", []),
            "preprocess_duplicate_check": preprocess_lineage["duplicate_check"],
            "rqalpha_group_task_target": EXPECTED_GROUP_TASKS,
        },
    }
    _atomic_json(output_dir / "factor_quick_check.json", quick_check)

    backtest_row = {
        "backtest_variant": BACKTEST_VARIANT,
        "non_pit": True,
        "oracle_lead_sessions": ORACLE_LEAD_SESSIONS,
        "oracle_last_legal_enabled": True,
        "factor_code": FACTOR_CODE,
        "mode": mode,
        "benchmark": benchmark_spec,
        "status": "PASS" if quick_check["ok"] else "FAIL",
        "summary": summary_records,
    }
    _atomic_json(output_dir / "backtest_row.json", backtest_row)
    report_lines = [
        f"# {FACTOR_CODE} — {mode} {BACKTEST_VARIANT} BACKTEST",
        "",
        f"- 状态: {'PASS' if quick_check['ok'] else 'FAIL'}",
        f"- 变体: `{BACKTEST_VARIANT}` (`non_pit=true`)",
        f"- Oracle: FMP 静态 `delistedDate` + 完整 OHLCV 合法 bar；有 D 取 latest legal <= D-{ORACLE_LEAD_SESSIONS}，缺 D 且 global L 未右删失时取 L。",
        f"- formal SHA-256: `{formal_identity['sha256']}`",
        f"- 调仓: `{output.params.rebalance_mode}` / horizon `{output.params.main_rebalance_period()}`",
        f"- Benchmark: `{benchmark_spec['label']}` (`{benchmark_spec['symbol']}`, role=`{benchmark_spec['role']}`)",
        "- 成交: T 日信号，下一 US session 收盘；单边费率 0.0015；order_shares 整股交易。",
        "- 分红: split-adjusted 成交价 + adjDividend 税前现金；不自动再投资，split event 关闭。",
        "- 基准复权: SOXX ETF proxy 使用 dividend-adjusted close；^IXIC 明确保持 NASDAQ Composite 价格指数。",
        "- 生命周期: 这是显式前视 oracle，不是 PIT/可实盘结果；pending sell 逐日重试。",
        "- 数据: FMP US OHLCV + dividend event + 静态 delistedDate matrix；last-legal 也是未来事实；未修改 quant_core。",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(_json_safe(summary_records), ensure_ascii=False, indent=2),
        "```",
        "",
    ]
    (output_dir / "FACTOR_REPORT.md").write_text(
        "\n".join(report_lines), encoding="utf-8"
    )


def _validate_benchmark_nav(
    long_nav: pd.DataFrame,
    benchmark_close: pd.Series,
    *,
    benchmark_symbol: str,
) -> None:
    required = {"long_nav", "benchmark_nav", "long_relative_nav"}
    missing = sorted(required - set(long_nav.columns))
    if missing:
        raise RuntimeError(
            f"{benchmark_symbol} long_nav 缺基准列: {missing}"
        )
    expected_close = benchmark_close.reindex(long_nav.index)
    if expected_close.empty or not np.isfinite(expected_close.to_numpy(dtype=float)).all():
        raise RuntimeError(f"{benchmark_symbol} benchmark close 对齐后含缺值")
    expected_nav = expected_close / expected_close.iloc[0]
    actual_nav = long_nav["benchmark_nav"].astype(float)
    if not np.allclose(
        actual_nav.to_numpy(),
        expected_nav.to_numpy(dtype=float),
        rtol=0.0,
        atol=1e-12,
        equal_nan=False,
    ):
        raise RuntimeError(f"{benchmark_symbol} benchmark_nav 与 matrix close 不一致")
    expected_relative = long_nav["long_nav"].astype(float) / actual_nav
    actual_relative = long_nav["long_relative_nav"].astype(float)
    if not np.allclose(
        actual_relative.to_numpy(),
        expected_relative.to_numpy(),
        rtol=0.0,
        atol=1e-12,
        equal_nan=False,
    ):
        raise RuntimeError(f"{benchmark_symbol} long_relative_nav 代数关系不一致")


def _validate_mode_outputs(
    output_dir: Path,
    task_root: Path,
    *,
    identity: dict[str, Any],
    benchmark_close: pd.Series,
) -> dict[str, Any]:
    missing: list[str] = []
    unreadable: list[str] = []
    for name in REQUIRED_PARQUETS:
        path = output_dir / name
        if not path.is_file():
            missing.append(name)
            continue
        try:
            pd.read_parquet(path)
        except Exception as exc:  # noqa: BLE001
            unreadable.append(f"{name}: {type(exc).__name__}: {exc}")
    for name in REQUIRED_JSON:
        path = output_dir / name
        if not path.is_file():
            missing.append(name)
            continue
        try:
            _read_standard_output_json(path, name=name)
        except Exception as exc:  # noqa: BLE001
            unreadable.append(f"{name}: {type(exc).__name__}: {exc}")
    if not (output_dir / "FACTOR_REPORT.md").is_file():
        missing.append("FACTOR_REPORT.md")
    for name in REQUIRED_CHARTS:
        if not (output_dir / "charts" / name).is_file():
            missing.append(f"charts/{name}")

    expected_labels = [f"group_{index}" for index in range(EXPECTED_GROUP_TASKS)]
    task_successes = [task_root / label / "_SUCCESS.json" for label in expected_labels]
    missing_labels = [
        label
        for label, path in zip(expected_labels, task_successes, strict=True)
        if not path.is_file()
    ]
    if missing_labels:
        missing.append(
            f"rqalpha_group_markers={EXPECTED_GROUP_TASKS - len(missing_labels)}/"
            f"{EXPECTED_GROUP_TASKS}; missing={missing_labels}"
        )
    all_marker_paths = sorted(task_root.glob("*/_SUCCESS.json"))
    expected_marker_paths = {path.resolve() for path in task_successes}
    unknown_extra = [
        str(path)
        for path in all_marker_paths
        if path.resolve() not in expected_marker_paths
    ]
    if unknown_extra:
        unreadable.append(f"未知额外 task marker: {unknown_extra}")
    task_marker_identity: dict[str, Any] = {}
    for label, path in zip(expected_labels, task_successes, strict=True):
        if not path.is_file():
            continue
        try:
            marker = _read_json(path)
            if marker.get("label") != label:
                raise ValueError(f"marker label={marker.get('label')!r} != {label!r}")
            if not re.fullmatch(r"[0-9a-f]{64}", str(marker.get("spec_sha256", ""))):
                raise ValueError("marker spec_sha256 非法")
            _, artifact_paths, _ = _task_paths(task_root, label)
            policy_sha = identity["matrices"]["execution_policy"][
                "identity_sha256"
            ]
            dividend_sha = identity["matrices"][FMP_DIVIDEND_EVENT][
                "storage_sha256"
            ]
            dividend_consumer = identity["matrices"][
                "dividend_consumer_view"
            ]
            nav = _validate_task_artifacts(
                artifact_paths=artifact_paths,
                marker=marker,
                expected_policy_sha256=policy_sha,
                expected_dividend_sha256=dividend_sha,
                expected_dividend_consumer_sha256=dividend_consumer[
                    "consumer_values_sha256"
                ],
                expected_dividend_consumer_rows=int(
                    dividend_consumer["consumer_rows"]
                ),
                expected_end_date=END_DATE,
            )
            task_marker_identity[label] = {
                "spec_sha256": marker["spec_sha256"],
                "execution_policy_sha256": marker["execution_policy_sha256"],
                "dividend_matrix_sha256": marker["dividend_matrix_sha256"],
                "artifact_sha256": marker["artifact_sha256"],
                "marker_sha256": _sha256_file(path),
                "rows": int(len(nav)),
            }
        except Exception as exc:  # noqa: BLE001
            unreadable.append(f"{path}: {type(exc).__name__}: {exc}")

    if missing or unreadable:
        raise RuntimeError(
            "回测 artifact gate FAIL: "
            f"missing={missing} unreadable={unreadable}"
        )
    summary = pd.read_parquet(output_dir / "summary.parquet")
    yearly = pd.read_parquet(output_dir / "summary_by_year.parquet")
    group_nav = pd.read_parquet(output_dir / "group_nav.parquet")
    long_nav = pd.read_parquet(output_dir / "long_nav.parquet")
    ic_series = pd.read_parquet(output_dir / "ic_series.parquet")
    if summary.empty or yearly.empty or long_nav.empty or ic_series.empty:
        raise RuntimeError("回测核心标准产物存在空表")
    if group_nav.shape[1] != 20:
        raise RuntimeError(f"group_nav 分组数={group_nav.shape[1]} != 20")
    _validate_benchmark_nav(
        long_nav,
        benchmark_close,
        benchmark_symbol=identity["benchmark"]["symbol"],
    )
    leakage = _read_json(output_dir / "leakage_audit.json")
    if leakage.get("status") == "FAIL":
        raise RuntimeError(f"leakage audit FAIL: {leakage.get('findings')}")
    params_on_disk = _read_json(output_dir / "params.json")
    expected_params = identity["params"]
    if params_on_disk != expected_params:
        raise RuntimeError("params.json 与运行身份不一致")
    runtime_inputs = _read_json(output_dir / "runtime_inputs.json")
    runtime_benchmark = runtime_inputs.get("benchmark", {})
    if (
        runtime_benchmark.get("symbol") != identity["benchmark"]["symbol"]
        or runtime_benchmark.get("role") != identity["benchmark"]["role"]
        or runtime_benchmark.get("benchmark_field") != FMP_BENCHMARK_CLOSE
    ):
        raise RuntimeError("runtime_inputs benchmark 与运行身份不一致")
    return {
        "status": "PASS",
        "identity_sha256": identity["identity_sha256"],
        "rqalpha_group_tasks": len(task_marker_identity),
        "task_markers": task_marker_identity,
        "summary": summary.reset_index().to_dict("records"),
        "summary_by_year_rows": int(len(yearly)),
        "group_nav_shape": [int(group_nav.shape[0]), int(group_nav.shape[1])],
        "long_nav_rows": int(len(long_nav)),
        "ic_rows": int(len(ic_series)),
        "artifact_sha256": {
            name: _sha256_file(output_dir / name)
            for name in REQUIRED_PARQUETS
        },
        "artifact_content_sha256": {
            name: _dataframe_content_sha256(pd.read_parquet(output_dir / name))
            for name in REQUIRED_PARQUETS
        },
    }


def _validate_benchmark_branches(
    mode: str,
    branches: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    expected_slugs = {spec["slug"] for spec in BENCHMARK_SPECS}
    if set(branches) != expected_slugs:
        raise RuntimeError(
            f"{mode} benchmark 分支集合漂移: {sorted(set(branches) ^ expected_slugs)}"
        )
    first_slug = BENCHMARK_SPECS[0]["slug"]
    reference = branches[first_slug]
    for spec in BENCHMARK_SPECS[1:]:
        branch = branches[spec["slug"]]
        if branch["task_markers"] != reference["task_markers"]:
            raise RuntimeError(f"{mode} 两 benchmark 分支 group marker 身份不一致")
        for filename in BENCHMARK_INDEPENDENT_PARQUETS:
            left = reference["artifact_content_sha256"][filename]
            right = branch["artifact_content_sha256"][filename]
            if left != right:
                raise RuntimeError(
                    f"{mode} benchmark 无关产物漂移: {filename} {left} != {right}"
                )
    return {
        "status": "PASS",
        "mode": mode,
        "benchmark_slugs": sorted(branches),
        "rqalpha_group_tasks": EXPECTED_GROUP_TASKS,
        "shared_task_markers": reference["task_markers"],
        "benchmark_independent_sha256": {
            filename: reference["artifact_content_sha256"][filename]
            for filename in BENCHMARK_INDEPENDENT_PARQUETS
        },
    }


def run_mode(
    mode: str,
    *,
    raw_score: pd.DataFrame,
    processed_score: pd.DataFrame,
    close: pd.DataFrame,
    benchmarks: pd.DataFrame,
    formal_identity: dict[str, Any],
    matrix_identity: dict[str, Any],
    execution_policy: dict[str, Any],
    preprocess_lineage: dict[str, Any],
    matrix_root: Path,
    output_root: Path,
    run_dir: Path,
    progress_dir: Path,
    max_workers: int,
) -> dict[str, Any]:
    from quant_core.factor.backtest import run_score_backtest

    policy = _validated_execution_policy(execution_policy)
    if policy["identity_sha256"] != _US_EXECUTION_POLICY_SHA256:
        raise RuntimeError("run_mode execution policy 未在当前 coordinator 固化")
    benchmark_root = output_root / mode / "benchmarks"
    task_root = run_dir / "tasks" / mode
    branch_identities: dict[str, dict[str, Any]] = {}
    for spec in BENCHMARK_SPECS:
        params = backtest_params(mode, spec["symbol"])
        branch_identities[spec["slug"]] = _mode_identity(
            mode=mode,
            params=params,
            benchmark_spec=spec,
            formal_identity=formal_identity,
            matrix_identity=matrix_identity,
        )
    aggregate_payload = {
        "contract_version": OUTPUT_CONTRACT_VERSION,
        "backtest_variant": BACKTEST_VARIANT,
        "non_pit": True,
        "mode": mode,
        "branches": {
            slug: identity["identity_sha256"]
            for slug, identity in sorted(branch_identities.items())
        },
    }
    aggregate_identity = _identity_sha256(aggregate_payload)
    aggregate_success_path = benchmark_root / "_SUCCESS.json"

    benchmark_root.mkdir(parents=True, exist_ok=True)
    task_root.mkdir(parents=True, exist_ok=True)
    previous_task_root = os.environ.get("US_ABCM_BACKTEST_TASK_ROOT")
    os.environ["US_ABCM_BACKTEST_TASK_ROOT"] = str(task_root.resolve())
    _append_progress(
        progress_dir,
        {
            "phase": mode,
            "event": "start",
            "benchmarks": [spec["slug"] for spec in BENCHMARK_SPECS],
            "max_workers": int(max_workers),
            "max_tasks_per_child": 1,
            "rqalpha_group_tasks": EXPECTED_GROUP_TASKS,
            "output_root": str(output_root.resolve()),
        },
    )
    branches: dict[str, dict[str, Any]] = {}
    try:
        for benchmark_spec in BENCHMARK_SPECS:
            slug = benchmark_spec["slug"]
            params = backtest_params(mode, benchmark_spec["symbol"])
            identity = branch_identities[slug]
            output_dir = benchmark_root / slug
            output_success = output_dir / "_SUCCESS.json"
            if output_success.is_file():
                success = _read_json(output_success)
                if success.get("identity_sha256") != identity["identity_sha256"]:
                    raise RuntimeError(
                        f"{mode}/{slug} 既有成功产物身份漂移，拒绝覆盖"
                    )
                gate = _validate_mode_outputs(
                    output_dir,
                    task_root,
                    identity=identity,
                    benchmark_close=benchmarks[benchmark_spec["symbol"]],
                )
                if success.get("task_markers") != gate["task_markers"]:
                    raise RuntimeError(
                        f"{mode}/{slug} 已记录 group marker 身份漂移"
                    )
                branches[slug] = {
                    **gate,
                    "benchmark": benchmark_spec,
                }
                continue

            output_dir.mkdir(parents=True, exist_ok=True)
            identity_path = output_dir / "run_identity.json"
            if identity_path.is_file():
                existing = _read_json(identity_path)
                if existing.get("identity_sha256") != identity["identity_sha256"]:
                    raise RuntimeError(
                        f"{mode}/{slug} 既有未完成目录身份漂移，拒绝覆盖"
                    )
            elif any(output_dir.iterdir()):
                raise RuntimeError(
                    f"{mode}/{slug} 输出目录非空但缺运行身份，拒绝覆盖: {output_dir}"
                )
            else:
                _atomic_json(identity_path, identity)

            def benchmark_data_loader(field_name: str) -> pd.DataFrame:
                if field_name != FMP_BENCHMARK_CLOSE:
                    raise KeyError(f"US benchmark data_loader 不支持字段: {field_name}")
                return benchmarks.copy(deep=False)

            _append_progress(
                progress_dir,
                {
                    "phase": mode,
                    "benchmark": slug,
                    "event": "branch_start",
                },
            )
            with _patched_us_analysis_calendar(close.index):
                with _patched_us_group_runtime(raw_score.columns):
                    with ProcessPoolExecutor(
                        max_workers=max_workers,
                        mp_context=multiprocessing.get_context("spawn"),
                        max_tasks_per_child=1,
                        initializer=_init_us_worker,
                    ) as executor:
                        output = run_score_backtest(
                            raw_score,
                            output_dir,
                            params,
                            preprocessed_score=processed_score,
                            close=close,
                            target_universe=None,
                            tradeable=None,
                            benchmark_close=None,
                            data_loader=benchmark_data_loader,
                            write_legacy=False,
                            write_charts=True,
                            matrix_root=str(matrix_root),
                            matrix_preload=None,
                            max_workers=max_workers,
                            executor=executor,
                            use_running_total_optimization=False,
                        )
            _write_sidecars(
                output_dir,
                mode=mode,
                benchmark_spec=benchmark_spec,
                output=output,
                raw_score=raw_score,
                formal_identity=formal_identity,
                matrix_identity=matrix_identity,
                preprocess_lineage=preprocess_lineage,
            )
            gate = _validate_mode_outputs(
                output_dir,
                task_root,
                identity=identity,
                benchmark_close=benchmarks[benchmark_spec["symbol"]],
            )
            success = {
                **gate,
                "mode": mode,
                "benchmark": benchmark_spec,
                "completed_at_utc": _utc_now(),
                "identity_sha256": identity["identity_sha256"],
            }
            _atomic_json(output_success, success)
            _append_progress(
                progress_dir,
                {
                    "phase": mode,
                    "benchmark": slug,
                    "event": "branch_complete",
                    **gate,
                },
            )
            branches[slug] = success

        cross_gate = _validate_benchmark_branches(mode, branches)
        if aggregate_success_path.is_file():
            existing = _read_json(aggregate_success_path)
            if existing.get("identity_sha256") != aggregate_identity:
                raise RuntimeError(f"{mode} benchmark 聚合身份漂移，拒绝覆盖")
        aggregate_success = {
            **cross_gate,
            "contract_version": OUTPUT_CONTRACT_VERSION,
            "backtest_variant": BACKTEST_VARIANT,
            "non_pit": True,
            "identity_sha256": aggregate_identity,
            "completed_at_utc": _utc_now(),
            "branches": branches,
        }
        _atomic_json(aggregate_success_path, aggregate_success)
        _append_progress(
            progress_dir,
            {"phase": mode, "event": "complete", **cross_gate},
        )
        return aggregate_success
    finally:
        if previous_task_root is None:
            os.environ.pop("US_ABCM_BACKTEST_TASK_ROOT", None)
        else:
            os.environ["US_ABCM_BACKTEST_TASK_ROOT"] = previous_task_root


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--formal", type=Path, required=True)
    parser.add_argument("--formal-meta", type=Path, required=True)
    parser.add_argument("--matrix-root", type=Path, required=True)
    parser.add_argument(
        "--output-root",
        type=Path,
        required=True,
        help="NON_PIT_ORACLE_10D_LAST_LEGAL_GROSS_DIVIDEND 新 run 的独立输出根",
    )
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument(
        "--coordinator-state-dir",
        type=Path,
        default=None,
        help=(
            "single-mode coordinator 的独立 PID/进度/阶段门目录；"
            "all-mode 必须与 run-dir 相同"
        ),
    )
    parser.add_argument(
        "--mode",
        choices=("monthly", "weekly", "all"),
        default="all",
    )
    parser.add_argument("--max-workers", type=int, default=MAX_ALLOWED_WORKERS)
    parser.add_argument(
        "--expected-formal-sha256",
        default=EXPECTED_FORMAL_SHA256,
    )
    parser.add_argument("--preflight-only", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.max_workers < 1 or args.max_workers > MAX_ALLOWED_WORKERS:
        raise ValueError(
            f"max_workers 必须在 1..{MAX_ALLOWED_WORKERS}，实际 {args.max_workers}"
        )
    if not re.fullmatch(r"[0-9a-f]{64}", args.expected_formal_sha256):
        raise ValueError("expected formal SHA256 必须是 64 位小写十六进制")
    args.run_dir.mkdir(parents=True, exist_ok=True)
    run_dir_resolved = args.run_dir.resolve()
    legacy_output_root = (RESEARCH_DIR / "rounds" / "r2" / "backtests").resolve()
    output_root_absolute = Path(os.path.abspath(args.output_root))
    if output_root_absolute.is_symlink():
        raise ValueError("NON_PIT oracle output-root 不得为 symlink")
    output_root_resolved = output_root_absolute.resolve()
    if output_root_resolved.is_relative_to(
        legacy_output_root
    ) or legacy_output_root.is_relative_to(output_root_resolved):
        raise ValueError(
            "NON_PIT oracle output-root 必须与旧 rounds/r2/backtests 物理隔离"
        )
    if args.mode == "all":
        if args.coordinator_state_dir is not None and Path(
            os.path.abspath(args.coordinator_state_dir)
        ) != Path(os.path.abspath(args.run_dir)):
            raise ValueError("all-mode coordinator state 必须落在 run-dir 根")
        coordinator_state_dir = args.run_dir
    else:
        if args.coordinator_state_dir is None:
            raise ValueError(f"{args.mode} 必须显式传 coordinator-state-dir")
        coordinator_root = run_dir_resolved / "coordinators"
        if coordinator_root.is_symlink():
            raise ValueError("coordinators 状态根不得为 symlink")
        coordinator_root.mkdir(parents=False, exist_ok=True)
        expected_state_dir = coordinator_root / args.mode
        if expected_state_dir.is_symlink():
            raise ValueError(f"{args.mode} coordinator state 不得为 symlink")
        supplied_state_dir = Path(os.path.abspath(args.coordinator_state_dir))
        if supplied_state_dir != expected_state_dir:
            raise ValueError(
                f"{args.mode} coordinator state 必须精确落在: "
                f"{expected_state_dir}"
            )
        expected_state_dir.mkdir(parents=False, exist_ok=True)
        if (
            expected_state_dir.resolve() != expected_state_dir
            or expected_state_dir.resolve() == run_dir_resolved
        ):
            raise ValueError(f"{args.mode} coordinator state 物理边界非法")
        coordinator_state_dir = expected_state_dir
    _append_progress(
        coordinator_state_dir,
        {"phase": "preflight", "event": "start", "mode_scope": args.mode},
    )
    try:
        raw_score, formal_identity = validate_formal(
            args.formal,
            args.formal_meta,
            expected_sha256=args.expected_formal_sha256,
        )
        close, benchmarks, matrix_identity, execution_policy = preflight_matrices(
            args.matrix_root,
            raw_score,
        )
        policy_path = _stage_execution_policy(args.run_dir, execution_policy)
        dividend_matrix_sha256 = _stage_dividend_identity(matrix_identity)
        processed_score, preprocess_lineage = postprocess_formal(raw_score)
        preflight = {
            "status": "PASS",
            "completed_at_utc": _utc_now(),
            "formal": formal_identity,
            "matrices": matrix_identity,
            "execution_policy": {
                "path": str(policy_path.resolve()),
                "identity_sha256": execution_policy["identity_sha256"],
                "counts": execution_policy["counts"],
            },
            "execution_helper_sha256": _execution_helper_sha256(),
            "dividend_matrix_sha256": dividend_matrix_sha256,
            "preprocess": preprocess_lineage,
        }
        _atomic_json(coordinator_state_dir / "preflight.json", preflight)
        _append_progress(
            coordinator_state_dir,
            {"phase": "preflight", "event": "complete", "mode_scope": args.mode},
        )
        if args.preflight_only:
            print(json.dumps(_json_safe(preflight), ensure_ascii=False, indent=2))
            return 0

        args.output_root.mkdir(parents=True, exist_ok=True)
        output_identity_path = args.output_root / "run_identity.json"
        output_identity = {
            "contract_version": OUTPUT_CONTRACT_VERSION,
            "backtest_variant": BACKTEST_VARIANT,
            "non_pit": True,
            "oracle_lead_sessions": ORACLE_LEAD_SESSIONS,
            "oracle_last_legal_enabled": True,
            "run_dir": str(args.run_dir.resolve()),
            "formal_sha256": formal_identity["sha256"],
            "execution_policy_sha256": execution_policy["identity_sha256"],
            "dividend_matrix_sha256": dividend_matrix_sha256,
            "execution_helper_sha256": _execution_helper_sha256(),
            "driver_sha256": _sha256_file(Path(__file__)),
            "spec_sha256": _sha256_file(SPEC_PATH),
        }
        output_identity = {
            **output_identity,
            "identity_sha256": _identity_sha256(output_identity),
        }
        if output_identity_path.is_file():
            if _read_json(output_identity_path) != output_identity:
                raise RuntimeError("NON_PIT oracle output-root 既有 run identity 漂移")
        elif any(args.output_root.iterdir()):
            raise RuntimeError(
                "NON_PIT oracle output-root 非空但缺 run_identity.json"
            )
        else:
            _atomic_json(output_identity_path, output_identity)

        modes = ("monthly", "weekly") if args.mode == "all" else (args.mode,)
        results: dict[str, Any] = {}
        for mode in modes:
            results[mode] = run_mode(
                mode,
                raw_score=raw_score,
                processed_score=processed_score,
                close=close,
                benchmarks=benchmarks,
                formal_identity=formal_identity,
                matrix_identity=matrix_identity,
                execution_policy=execution_policy,
                preprocess_lineage=preprocess_lineage,
                matrix_root=args.matrix_root,
                output_root=args.output_root,
                run_dir=args.run_dir,
                progress_dir=coordinator_state_dir,
                max_workers=args.max_workers,
            )
        expected_modes = {"monthly", "weekly"} if args.mode == "all" else {args.mode}
        if set(results) != expected_modes:
            raise RuntimeError(
                f"coordinator mode 集漂移: expected={sorted(expected_modes)} "
                f"actual={sorted(results)}"
            )
        non_pass = {
            mode: result.get("status")
            for mode, result in results.items()
            if result.get("status") != "PASS"
        }
        if non_pass:
            raise RuntimeError(f"coordinator mode 门禁未通过: {non_pass}")
        run_success = {
            "status": "PASS",
            "contract_version": OUTPUT_CONTRACT_VERSION,
            "backtest_variant": BACKTEST_VARIANT,
            "non_pit": True,
            "oracle_lead_sessions": ORACLE_LEAD_SESSIONS,
            "oracle_last_legal_enabled": True,
            "completed_at_utc": _utc_now(),
            "scope": "run" if args.mode == "all" else "mode_coordinator",
            "mode_scope": args.mode,
            "output_root": str(args.output_root.resolve()),
            "execution_policy_sha256": execution_policy["identity_sha256"],
            "dividend_matrix_sha256": dividend_matrix_sha256,
            "execution_helper_sha256": _execution_helper_sha256(),
            "modes": results,
        }
        success_path = (
            args.run_dir / "_SUCCESS.json"
            if args.mode == "all"
            else coordinator_state_dir / "_SUCCESS.json"
        )
        _atomic_json(success_path, run_success)
        print(json.dumps(_json_safe(run_success), ensure_ascii=False, indent=2))
        return 0
    except BaseException as exc:
        failure = {
            "status": "FAILED",
            "failed_at_utc": _utc_now(),
            "error_type": type(exc).__name__,
            "error": str(exc),
            "traceback": traceback.format_exc(),
        }
        failure_path = coordinator_state_dir / (
            f"_FAILED.{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}.json"
        )
        _atomic_json(failure_path, failure)
        _append_progress(
            coordinator_state_dir,
            {
                "phase": "master" if args.mode == "all" else args.mode,
                "event": "failed",
                "mode_scope": args.mode,
                **failure,
            },
        )
        raise


if __name__ == "__main__":
    sys.exit(main())
