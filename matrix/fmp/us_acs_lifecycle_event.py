"""FMP/SEC 美股生命周期事件的 PIT 状态 matrix。

raw 来源为 ``.data/raw/fmp/us_acs_lifecycle_event/{year}.parquet``。FMP 只提供
filing 索引；事件含义、证券名称与生效日必须由同 accession 的 SEC 原文确认。
SEC ``acceptedDate`` 仅用于审计，公开可见日固定为 ``filingDate``。
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError

_CALENDAR_MATRIX = "fmp_us_all_market_trading_calendar_1d_is_open"
_RAW_FIELDS = (
    "symbol",
    "cik",
    "event_type",
    "accepted_at_et",
    "source_filing_date",
    "ann_date",
    "effective_suspend_date",
    "source_accession",
    "source_form_type",
    "source_url",
    "source_sha256",
    "source_exchange",
    "successor_symbol",
    "successor_exchange",
    "security_type",
    "extraction_rule_version",
    "extraction_status",
)
_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "incremental_with_overlap",
    "overlap_days": 10,
    "merge_policy": "keep_last",
    "select_columns": list(_RAW_FIELDS),
}
_PRIMARY_EVENT = "primary_listing_suspension"
_NON_COMMON_EVENT = "security_classification"
_BLOCKING_STATUSES = frozenset({"review_required", "error"})
_ACCESSION_PATTERN = re.compile(r"^\d{10}-\d{2}-\d{6}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _output(matrix_name: str, field: str, description: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name,
        fields_spec={
            "date_col": "biz_date",
            "ann_date_col": "ann_date",
            "biz_date_col": "biz_date",
            "symbol_col": "symbol",
            "field": field,
        },
        md_overrides={
            "matrix_source": "fmp SEC filing index + exact SEC accession document",
            "transform_desc": description,
            "raw_fields": list(_RAW_FIELDS),
            "extract_snippet": (
                "SEC filingDate is the public PIT date; acceptedDate is audit-only; "
                "static FMP delistedDate/isActivelyTrading are never consumed"
            ),
        },
    )


def _calendar_sessions(calendar: pd.DataFrame) -> pd.DatetimeIndex:
    if not isinstance(calendar.index, pd.MultiIndex) or calendar.index.nlevels != 2:
        raise MatrixBuildError(f"{_CALENDAR_MATRIX} 必须是双 index matrix")
    ann = pd.DatetimeIndex(calendar.index.get_level_values("ann_date")).normalize()
    biz = pd.DatetimeIndex(calendar.index.get_level_values("biz_date")).normalize()
    if not ann.equals(biz) or biz.has_duplicates or not biz.is_monotonic_increasing:
        raise MatrixBuildError(
            f"{_CALENDAR_MATRIX} 必须满足 ann_date==biz_date、唯一且单调"
        )
    if biz.empty:
        raise MatrixBuildError(f"{_CALENDAR_MATRIX} 为空")
    return biz


def _normalize_lifecycle_raw(raw: pd.DataFrame) -> pd.DataFrame:
    missing = sorted(set(_RAW_FIELDS) - set(raw.columns))
    if missing:
        raise MatrixBuildError(f"FMP us_acs_lifecycle_event raw 缺字段: {missing}")
    if raw.empty:
        raise MatrixBuildError("FMP us_acs_lifecycle_event raw 为空")

    out = raw.loc[:, _RAW_FIELDS].copy()
    for column in (
        "symbol",
        "event_type",
        "source_accession",
        "source_form_type",
        "source_url",
        "source_sha256",
        "source_exchange",
        "security_type",
        "extraction_rule_version",
        "extraction_status",
    ):
        out[column] = out[column].astype("string").str.strip()
    out["symbol"] = out["symbol"].str.upper()
    out["event_type"] = out["event_type"].str.lower()
    out["extraction_status"] = out["extraction_status"].str.lower()
    out["source_accession"] = out["source_accession"].str.replace(
        r"^.*?(\d{10}-\d{2}-\d{6}).*$", r"\1", regex=True
    )
    out["source_sha256"] = out["source_sha256"].str.lower()

    required_text = (
        "symbol",
        "event_type",
        "source_accession",
        "source_form_type",
        "source_url",
        "source_sha256",
        "extraction_rule_version",
        "extraction_status",
    )
    empty_text = {
        column: int(out[column].isna().sum() + out[column].eq("").sum())
        for column in required_text
        if out[column].isna().any() or out[column].eq("").any()
    }
    if empty_text:
        raise MatrixBuildError(f"FMP lifecycle raw 必填文本为空: {empty_text}")
    if not out["source_accession"].str.fullmatch(_ACCESSION_PATTERN).all():
        raise MatrixBuildError("FMP lifecycle raw 含非法 SEC accession")
    if not out["source_sha256"].str.fullmatch(_SHA256_PATTERN).all():
        raise MatrixBuildError("FMP lifecycle raw 含非法 source_sha256")
    if out.duplicated(["symbol", "source_accession", "event_type"]).any():
        raise MatrixBuildError(
            "FMP lifecycle raw 主键 (symbol,source_accession,event_type) 重复"
        )

    blocking = out["extraction_status"].isin(_BLOCKING_STATUSES)
    if blocking.any():
        counts = out.loc[blocking, "extraction_status"].value_counts().to_dict()
        raise MatrixBuildError(f"FMP lifecycle raw 仍有未裁定/错误事件: {counts}")

    # FMP acceptedDate 仅是审计字段：provider 可以缺失，且不得据此回填或
    # 前移公开 filingDate。非空值仍校验为可解析时间，防止不可审计脏值落入
    # 正式 matrix；后续所有可交易判断只使用 ann_date/source_filing_date。
    accepted_text = out["accepted_at_et"].astype("string").str.strip()
    accepted_present = accepted_text.notna() & accepted_text.ne("")
    accepted_valid = pd.to_datetime(
        accepted_text.where(accepted_present),
        errors="coerce",
        format="mixed",
        utc=True,
    )
    for column in ("source_filing_date", "ann_date", "effective_suspend_date"):
        out[column] = pd.to_datetime(
            out[column], errors="coerce", format="mixed"
        ).dt.normalize()
    if (accepted_present & accepted_valid.isna()).any():
        raise MatrixBuildError("FMP lifecycle raw 非空 accepted_at_et 日期无效")
    if out[["source_filing_date", "ann_date"]].isna().any().any():
        raise MatrixBuildError("FMP lifecycle raw filing/ann 日期无效")
    if not out["ann_date"].equals(out["source_filing_date"]):
        raise MatrixBuildError(
            "SEC lifecycle ann_date 必须逐行等于公开 filingDate，acceptedDate 仅审计"
        )
    # lifecycle parser 固定输出美东 ISO 字符串；这里只比较原始本地日期部分，
    # 不先转 UTC，避免 17:00 ET 被跨日后误判成次日接受。
    accepted_day = pd.to_datetime(
        accepted_text.str.slice(0, 10), errors="coerce"
    ).dt.normalize()
    if (accepted_present & accepted_day.gt(out["source_filing_date"])).any():
        raise MatrixBuildError("SEC accepted 日期不得晚于公开 filingDate")

    known_events = out["event_type"].isin({_PRIMARY_EVENT, _NON_COMMON_EVENT})
    if not known_events.all():
        unknown = sorted(out.loc[~known_events, "event_type"].unique().tolist())
        raise MatrixBuildError(f"FMP lifecycle raw 含未知 event_type: {unknown}")
    invalid_status_combo = (
        out["event_type"].eq(_PRIMARY_EVENT)
        & ~out["extraction_status"].isin(
            {"exit_candidate", "no_exit", "pit_warning"}
        )
    ) | (
        out["event_type"].eq(_NON_COMMON_EVENT)
        & ~out["extraction_status"].eq("non_common")
    )
    if invalid_status_combo.any():
        combinations = (
            out.loc[invalid_status_combo, ["event_type", "extraction_status"]]
            .drop_duplicates()
            .to_dict("records")
        )
        raise MatrixBuildError(f"FMP lifecycle event/status 组合非法: {combinations}")

    primary = out["event_type"].eq(_PRIMARY_EVENT) & out[
        "extraction_status"
    ].eq("exit_candidate")
    if out.loc[primary, "effective_suspend_date"].isna().any():
        raise MatrixBuildError("primary_listing_suspension 缺明确 effective_suspend_date")
    if out.loc[primary, "effective_suspend_date"].lt(out.loc[primary, "ann_date"]).any():
        raise MatrixBuildError("停牌/摘牌生效日早于公开公告日")
    warning = out["event_type"].eq(_PRIMARY_EVENT) & out[
        "extraction_status"
    ].eq("pit_warning")
    if out.loc[warning, "effective_suspend_date"].notna().any():
        raise MatrixBuildError("pit_warning 不得携带 effective_suspend_date")
    non_common = out["event_type"].eq(_NON_COMMON_EVENT) & out[
        "extraction_status"
    ].eq("non_common")
    if out.loc[non_common, "security_type"].isna().any() or out.loc[
        non_common, "security_type"
    ].eq("").any():
        raise MatrixBuildError("security_classification_non_common 缺官方 security_type")
    return out


def build_lifecycle_views(
    raw: pd.DataFrame,
    calendar: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """矢量化生成风险警告、退出命令、非主板状态与非普通股状态。"""

    events = _normalize_lifecycle_raw(raw)
    sessions = _calendar_sessions(calendar)
    session_values = sessions.to_numpy(dtype="datetime64[ns]")
    index = pd.MultiIndex.from_arrays(
        [sessions, sessions], names=["ann_date", "biz_date"]
    )

    warning_events = events.loc[
        events["event_type"].eq(_PRIMARY_EVENT)
        & events["extraction_status"].eq("pit_warning")
    ].copy()
    warning_starts = warning_events.groupby("symbol", sort=True)["ann_date"].min()
    warning_columns = pd.Index(warning_starts.index.astype(str), name="symbol")
    warning_values = np.full(
        (len(sessions), len(warning_columns)), np.nan, dtype="float32"
    )
    if len(warning_columns):
        warning_positions = np.searchsorted(
            session_values,
            warning_starts.to_numpy(dtype="datetime64[ns]"),
            side="right",
        )
        for column_position, row_position in enumerate(warning_positions):
            if row_position < len(sessions):
                warning_values[row_position:, column_position] = np.float32(1.0)
    warning = pd.DataFrame(
        warning_values,
        index=index,
        columns=warning_columns,
        dtype="float32",
    )

    primary = events.loc[
        events["event_type"].eq(_PRIMARY_EVENT)
        & events["extraction_status"].eq("exit_candidate")
    ].copy()
    primary_symbols = pd.Index(
        sorted(primary["symbol"].astype(str).unique()), name="symbol"
    )
    exit_values = np.full((len(sessions), len(primary_symbols)), np.nan, dtype="float32")
    if not primary.empty:
        announcement_values = primary["ann_date"].to_numpy(dtype="datetime64[ns]")
        next_positions = np.searchsorted(session_values, announcement_values, side="right")
        has_next = next_positions < len(sessions)
        safe_positions = np.minimum(next_positions, len(sessions) - 1)
        next_dates = session_values[safe_positions]
        effective_values = primary["effective_suspend_date"].to_numpy(
            dtype="datetime64[ns]"
        )
        executable = has_next & (next_dates < effective_values)
        if executable.any():
            row_positions = next_positions[executable]
            column_positions = primary_symbols.get_indexer(
                primary.loc[executable, "symbol"].astype(str)
            )
            exit_values[row_positions, column_positions] = 1.0
    exit_signal = pd.DataFrame(
        exit_values, index=index, columns=primary_symbols, dtype="float32"
    )

    primary_starts = (
        primary.groupby("symbol", sort=True)["effective_suspend_date"].min()
    )
    non_primary_columns = pd.Index(primary_starts.index.astype(str), name="symbol")
    non_primary_values = np.where(
        session_values[:, None]
        >= primary_starts.to_numpy(dtype="datetime64[ns]")[None, :],
        np.float32(1.0),
        np.float32(np.nan),
    )
    non_primary = pd.DataFrame(
        non_primary_values,
        index=index,
        columns=non_primary_columns,
        dtype="float32",
    )

    non_common_events = events.loc[
        events["event_type"].eq(_NON_COMMON_EVENT)
        & events["extraction_status"].eq("non_common")
    ]
    non_common_starts = non_common_events.groupby("symbol", sort=True)["ann_date"].min()
    non_common_columns = pd.Index(non_common_starts.index.astype(str), name="symbol")
    # 保留官方 filingDate 本身，即使它不是交易日。消费端由此才能精确计算
    # strict next official session；若只保留 session 状态，周末/休市日公告会
    # 被误推迟到再下一 session。其余行仍沿官方 session 轴展开状态。
    non_common_dates = sessions.union(
        pd.DatetimeIndex(non_common_starts.to_numpy(dtype="datetime64[ns]"))
    ).sort_values()
    non_common_index = pd.MultiIndex.from_arrays(
        [non_common_dates, non_common_dates], names=["ann_date", "biz_date"]
    )
    non_common_values = np.where(
        non_common_dates.to_numpy(dtype="datetime64[ns]")[:, None]
        >= non_common_starts.to_numpy(dtype="datetime64[ns]")[None, :],
        np.float32(1.0),
        np.float32(np.nan),
    )
    non_common = pd.DataFrame(
        non_common_values,
        index=non_common_index,
        columns=non_common_columns,
        dtype="float32",
    )
    return {
        "fmp_us_acs_lifecycle_1d_warning": warning,
        "fmp_us_acs_lifecycle_1d_exit_signal": exit_signal,
        "fmp_us_acs_lifecycle_1d_non_primary": non_primary,
        "fmp_us_acs_security_1d_non_common": non_common,
    }


class FmpUsAcsLifecycleMatrix(BaseMatrix):
    """一次装载官方事件并生成四张同日历、稀疏状态 matrix。"""

    matrix_name = "fmp_us_acs_lifecycle_1d_exit_signal"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_lifecycle_event"
    matrix_source = "FMP SEC filing index + exact SEC accession document"
    transform_desc = (
        "filingDate as public PIT date; strict next official US session warning/exit; "
        "effective-date non-primary state; official-title non-common state"
    )
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_lifecycle_event.py"
    rebuild_hint = (
        "先按 FMP canonical pipeline 完成 us_acs_lifecycle_event raw 与人工复核门，"
        "再 class-first build 任一生命周期产出名"
    )
    scope = "NYSE/NASDAQ/AMEX 普通股候选中的 SEC 可证生命周期事件"
    adjusted = "not applicable"
    frequency = "1d / PIT event state"
    known_limitations = (
        "SEC acceptedDate 不是公开可见日；本 matrix 使用 filingDate，晚间接受不会前移公告。",
        "pit_warning 只表达可信但无精确生效日的风险，并从 filingDate 严格下一官方 session 起生效；"
        "它不生成停牌生效日、non_primary 或可执行退出。",
        "没有明确生效日或没有 T+1 合法窗口的公告不会生成退出命令。",
        "缺事件保持 NaN，绝不解释为仍上市或普通股，也不使用静态 FMP delistedDate。",
        "非普通股只接受 SEC 原文证券名称的确定性分类，不按 ticker 后缀或价格猜测。",
        "non_common 输出额外保留非交易日 filingDate 行，供消费端精确计算 strict next session。",
    )
    loader = _LOADER
    outputs = (
        _output(
            "fmp_us_acs_lifecycle_1d_warning",
            "pit_warning",
            "value=1 persistently from strict next official US session after a manually reviewed public filing with credible risk but no exact effective date; never an executable exit",
        ),
        _output(
            "fmp_us_acs_lifecycle_1d_exit_signal",
            "exit_signal",
            "value=1 only on strict next session after public filingDate and before effective suspension",
        ),
        _output(
            "fmp_us_acs_lifecycle_1d_non_primary",
            "non_primary",
            "value=1 from explicit primary-listing suspension effective date; unknown remains NaN",
        ),
        _output(
            "fmp_us_acs_security_1d_non_common",
            "non_common",
            "value=1 from SEC-public official non-common security title; filingDate rows are retained even off-session; unknown remains NaN",
        ),
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_lifecycle_event",
            ref_type="raw",
            fields=_RAW_FIELDS,
        ),
        MatrixDependency(
            ref=_CALENDAR_MATRIX,
            ref_type="matrix",
            fields=("us",),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(
            self.dependencies[0],
            loader=_LOADER,
            date_col="ann_date",
            unique_key=("symbol", "source_accession", "event_type"),
            start=ctx.since,
        )
        calendar = ctx.load_matrix(_CALENDAR_MATRIX, keep_ann=True)
        return build_lifecycle_views(raw, calendar)
