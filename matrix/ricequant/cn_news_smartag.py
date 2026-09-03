"""Smartag 无 Topic 的工具侧 PIT 新闻检索语料。"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any

import pandas as pd

from quant_core.matrix import (
    BaseMatrix,
    MatrixDependency,
    MatrixFrameStream,
)
from quant_core.matrix.raw_loader import MatrixBuildError

SEARCH_CORPUS_MATRIX = "ricequant_cn_market_news_pit_search"
SEARCH_CONTRACT_VERSION = "smartag_market_news_search.v1"
EVENT_LIST_ENCODING = "ascii_record_separator_v1"
EVENT_LIST_SEPARATOR = "\x1e"
INDEX_NAMES = ("ann_date", "biz_date", "document_id")
STREAM_BATCH_SIZE = 100_000

NEWS_FIELDS = (
    "operation",
    "news_id",
    "news_ts",
    "news_original_ts",
    "news_title",
    "news_title_cn",
    "news_summary",
    "news_source",
    "news_url",
    "whitelist_flag",
    "capture_ts",
    "source_path_rel",
    "source_file_sha256",
    "source_row_number",
)
NEWS_DELIVERY_IDENTITY_FIELDS = (
    "operation",
    "news_id",
    "news_ts",
    "news_original_ts",
    "news_title",
    "news_title_cn",
    "news_summary",
    "news_source",
    "news_url",
    "whitelist_flag",
)
EVENT_LABEL_FIELDS = (
    "operation",
    "event_code",
    "chinese_name",
    "news_id",
    "news_ts",
    "capture_ts",
    "source_path_rel",
    "source_file_sha256",
    "source_row_number",
)
EVENT_DICTIONARY_FIELDS = (
    "operation",
    "event_code",
    "event_name",
    "event_importance",
    "inclusion_date",
    "update_time",
    "capture_ts",
    "source_path_rel",
    "source_file_sha256",
    "source_row_number",
)


def _strings(series: pd.Series) -> pd.Series:
    values = series.astype("string").str.strip()
    return values.mask(values.isin(["", "None", "nan", "NaT", "<NA>"]))


def _local_timestamps(series: pd.Series) -> pd.Series:
    values = pd.to_datetime(series, errors="coerce")
    timezone = getattr(values.dt, "tz", None)
    if timezone is None:
        return values.dt.tz_localize(
            "Asia/Shanghai",
            ambiguous="NaT",
            nonexistent="NaT",
        )
    return values.dt.tz_convert("Asia/Shanghai")


def _stable_frame_fingerprint(frame: pd.DataFrame, columns: list[str]) -> bytes:
    if frame.empty:
        return b""
    values = pd.util.hash_pandas_object(
        frame.loc[:, columns],
        index=False,
        categorize=False,
    ).to_numpy(dtype="uint64", copy=False)
    return values.tobytes()


def _joined_string_lists(series: pd.Series) -> pd.Series:
    """以稳定字符串编码列表，避免全空 batch 推断出不同 parquet schema。"""
    import pyarrow as pa
    import pyarrow.compute as pc

    array = pa.array(
        series,
        type=pa.list_(pa.string()),
        from_pandas=True,
    )
    joined = pc.binary_join(array, EVENT_LIST_SEPARATOR)
    return pd.Series(
        joined.to_pylist(),
        index=series.index,
        dtype="string",
    )


@dataclass(frozen=True)
class NewsNormalizationResult:
    records: pd.DataFrame
    quarantine_counts: dict[str, int]
    quarantine_fingerprint_bytes: bytes


@dataclass(frozen=True)
class EventEvidenceResult:
    evidence: pd.DataFrame
    counters: dict[str, int]


@dataclass(frozen=True)
class AmbiguousNewsVersions:
    keys: pd.MultiIndex
    row_count: int


@dataclass(frozen=True)
class DuplicateDeliveryAudit:
    duplicate_source_hashes: frozenset[str]
    duplicate_rows: int
    groups: tuple[dict[str, Any], ...]


@dataclass
class _DeliverySignatureState:
    source_file_sha256: str
    source_path_rel: str
    row_count: int = 0
    last_source_row_number: int = 0
    digest: Any = field(default_factory=sha256)


@dataclass
class CorpusAudit:
    """流式构建审计累加器；不保留正文或 quarantine 行。"""

    counters: Counter[str] = field(default_factory=Counter)
    operation_counts: Counter[str] = field(default_factory=Counter)
    quarantine_counts: Counter[str] = field(default_factory=Counter)
    source_file_hashes: set[str] = field(default_factory=set)
    source_years: set[int] = field(default_factory=set)
    _record_digest: Any = field(default_factory=sha256)
    _quarantine_digest: Any = field(default_factory=sha256)
    exact_delivery_duplicate_groups: list[dict[str, Any]] = field(
        default_factory=list
    )

    def register_duplicate_deliveries(
        self,
        result: DuplicateDeliveryAudit,
    ) -> None:
        self.counters["exact_delivery_duplicate_source_files"] += len(
            result.duplicate_source_hashes
        )
        self.counters["exact_delivery_duplicate_rows"] += (
            result.duplicate_rows
        )
        self.exact_delivery_duplicate_groups.extend(result.groups)

    def update(
        self,
        raw: pd.DataFrame,
        result: NewsNormalizationResult,
    ) -> None:
        self.counters["raw_rows"] += len(raw)
        self.counters["output_rows"] += len(result.records)
        self.operation_counts.update(_strings(raw["operation"]).fillna("MISSING").str.upper().tolist())
        self.quarantine_counts.update(result.quarantine_counts)
        hashes = _strings(raw["source_file_sha256"]).dropna().astype(str)
        self.source_file_hashes.update(hashes.unique().tolist())
        years = _local_timestamps(raw["news_ts"]).dt.year.dropna().astype(int)
        self.source_years.update(years.unique().tolist())
        if not result.records.empty:
            payload = result.records.reset_index()
            self._record_digest.update(
                _stable_frame_fingerprint(
                    payload,
                    [
                        *INDEX_NAMES,
                        "operation",
                        "content_fingerprint64",
                    ],
                )
            )
        self._quarantine_digest.update(result.quarantine_fingerprint_bytes)

    def update_event_evidence(self, result: EventEvidenceResult) -> None:
        self.counters.update(result.counters)

    def manifest(self) -> dict[str, Any]:
        corpus_identity = {
            "contract_version": SEARCH_CONTRACT_VERSION,
            "source_file_hashes": sorted(self.source_file_hashes),
            "record_digest": self._record_digest.hexdigest(),
            "quarantine_digest": self._quarantine_digest.hexdigest(),
            "operation_counts": dict(sorted(self.operation_counts.items())),
            "quarantine_counts": dict(sorted(self.quarantine_counts.items())),
        }
        corpus_version = sha256(
            json.dumps(
                corpus_identity,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        return {
            "schema_version": "market_news_search_corpus_manifest.v1",
            "matrix_name": SEARCH_CORPUS_MATRIX,
            "contract_version": SEARCH_CONTRACT_VERSION,
            "corpus_version": corpus_version,
            "topic_tagging": False,
            "llm_labeling": False,
            "active_training_channel": False,
            "event_list_encoding": EVENT_LIST_ENCODING,
            "source_years": sorted(self.source_years),
            "source_file_hashes": sorted(self.source_file_hashes),
            "counters": dict(sorted(self.counters.items())),
            "operation_counts": dict(sorted(self.operation_counts.items())),
            "has_revisions_or_tombstones": bool(self.operation_counts.get("U", 0) or self.operation_counts.get("D", 0)),
            "quarantine_counts": dict(sorted(self.quarantine_counts.items())),
            "exact_delivery_duplicate_groups": sorted(
                self.exact_delivery_duplicate_groups,
                key=lambda item: (
                    str(item["year"]),
                    str(item["semantic_digest"]),
                ),
            ),
            "record_digest": self._record_digest.hexdigest(),
            "quarantine_digest": self._quarantine_digest.hexdigest(),
        }


def build_event_evidence(
    labels: pd.DataFrame,
    event_dictionary: pd.DataFrame,
) -> EventEvidenceResult:
    """按新闻版本聚合可见事件标签；只提供可解释重要度证据。"""
    missing_labels = set(EVENT_LABEL_FIELDS) - set(labels.columns)
    missing_dictionary = set(EVENT_DICTIONARY_FIELDS) - set(event_dictionary.columns)
    if missing_labels:
        raise MatrixBuildError(f"Smartag news_event_label 缺字段: {sorted(missing_labels)}")
    if missing_dictionary:
        raise MatrixBuildError(f"Smartag event_dictionary 缺字段: {sorted(missing_dictionary)}")

    dictionary = event_dictionary.loc[
        :,
        EVENT_DICTIONARY_FIELDS,
    ].copy()
    dictionary["event_code"] = _strings(dictionary["event_code"])
    dictionary["operation"] = _strings(dictionary["operation"]).str.upper()
    dictionary["inclusion_date"] = _local_timestamps(dictionary["inclusion_date"])
    dictionary["update_time"] = _local_timestamps(dictionary["update_time"])
    dictionary = dictionary.loc[dictionary["event_code"].notna()]
    duplicate_dictionary_codes = dictionary["event_code"].duplicated(keep=False)
    if bool(duplicate_dictionary_codes.any()):
        examples = dictionary.loc[duplicate_dictionary_codes, "event_code"].drop_duplicates().head(5).tolist()
        raise MatrixBuildError(
            "Smartag event_dictionary 存在同 code 多版本，当前 corpus "
            "不能证明逐新闻截面的字典状态，拒绝使用未来终态重要度: "
            f"{examples}"
        )
    dictionary = dictionary.sort_values(
        [
            "event_code",
            "update_time",
            "capture_ts",
            "source_path_rel",
            "source_file_sha256",
            "source_row_number",
        ],
        kind="stable",
    )
    dictionary = dictionary.loc[dictionary["operation"].ne("D")]
    importance_by_code = dictionary.set_index("event_code")["event_importance"]
    inclusion_by_code = dictionary.set_index("event_code")["inclusion_date"]

    delivery_audit = _duplicate_delivery_sources_from_frames(
        (labels,),
        identity_fields=(
            "operation",
            "event_code",
            "chinese_name",
            "news_id",
            "news_ts",
        ),
        year="event-label",
    )
    frame = labels.loc[:, EVENT_LABEL_FIELDS].copy()
    if delivery_audit.duplicate_source_hashes:
        source_hashes = _strings(frame["source_file_sha256"])
        frame = frame.loc[
            ~source_hashes.isin(delivery_audit.duplicate_source_hashes)
        ].copy()
    frame["operation"] = _strings(frame["operation"]).str.upper()
    frame["event_code"] = _strings(frame["event_code"])
    frame["event_name"] = _strings(frame["chinese_name"])
    frame["news_id"] = _strings(frame["news_id"])
    frame["news_ts"] = _local_timestamps(frame["news_ts"])
    valid = (
        frame["operation"].isin(["A", "U", "D"])
        & frame["event_code"].notna()
        & frame["news_id"].notna()
        & frame["news_ts"].notna()
    )
    invalid_count = int((~valid).sum())
    frame = frame.loc[valid].sort_values(
        [
            "news_id",
            "news_ts",
            "event_code",
            "capture_ts",
            "source_path_rel",
            "source_file_sha256",
            "source_row_number",
        ],
        kind="stable",
    )
    duplicated = frame.duplicated(
        ["news_id", "news_ts", "event_code"],
        keep=False,
    )
    duplicate_count = int(duplicated.sum())
    # 同一可见时点的标签冲突无法用本地 capture 顺序证明供应商先后；
    # 仅丢弃该标签证据，不丢弃新闻本身。
    frame = frame.loc[~duplicated]
    frame = frame.loc[frame["operation"].ne("D")].copy()
    frame["event_importance"] = pd.to_numeric(
        frame["event_code"].map(importance_by_code),
        errors="coerce",
    ).astype("Int8")
    inclusion = frame["event_code"].map(inclusion_by_code)
    visible_importance = inclusion.notna() & (inclusion <= frame["news_ts"])
    frame.loc[~visible_importance, "event_importance"] = pd.NA
    frame = frame.sort_values(
        ["news_id", "news_ts", "event_code"],
        kind="stable",
    )
    if frame.empty:
        evidence = pd.DataFrame(
            columns=[
                "news_id",
                "news_ts",
                "event_codes",
                "event_names",
                "max_event_importance",
                "distinct_event_count",
            ]
        )
    else:
        import pyarrow as pa

        table = pa.Table.from_pandas(
            frame.loc[
                :,
                [
                    "news_id",
                    "news_ts",
                    "event_code",
                    "event_name",
                    "event_importance",
                ],
            ],
            preserve_index=False,
        )
        grouped = table.group_by(["news_id", "news_ts"]).aggregate(
            [
                ("event_code", "list"),
                ("event_name", "list"),
                ("event_importance", "max"),
                ("event_code", "count_distinct"),
            ]
        )
        evidence = grouped.to_pandas().rename(
            columns={
                "event_code_list": "event_codes",
                "event_name_list": "event_names",
                "event_importance_max": "max_event_importance",
                "event_code_count_distinct": "distinct_event_count",
            }
        )
        evidence["max_event_importance"] = pd.to_numeric(
            evidence["max_event_importance"],
            errors="coerce",
        ).astype("Int8")
        evidence["distinct_event_count"] = (
            pd.to_numeric(
                evidence["distinct_event_count"],
                errors="coerce",
            )
            .fillna(0)
            .astype("Int16")
        )
    evidence = evidence.set_index(["news_id", "news_ts"]).sort_index(kind="stable")
    return EventEvidenceResult(
        evidence=evidence,
        counters={
            "event_label_rows": len(labels),
            "event_label_canonical_rows": len(labels)
            - delivery_audit.duplicate_rows,
            "event_label_exact_delivery_duplicate_source_files": len(
                delivery_audit.duplicate_source_hashes
            ),
            "event_label_exact_delivery_duplicate_rows": (
                delivery_audit.duplicate_rows
            ),
            "event_label_invalid_rows": invalid_count,
            "event_label_duplicate_key_rows": duplicate_count,
            "event_evidence_news_versions": len(evidence),
        },
    )


def normalize_smartag_news_events(
    raw: pd.DataFrame,
    *,
    event_evidence: pd.DataFrame | None = None,
    ambiguous_news_versions: pd.MultiIndex | None = None,
) -> NewsNormalizationResult:
    """规范一个有界 raw batch，并将无效记录按单一原因 quarantine。"""
    missing = set(NEWS_FIELDS) - set(raw.columns)
    if missing:
        raise MatrixBuildError(f"Smartag news_info 缺字段: {sorted(missing)}")
    frame = raw.loc[:, NEWS_FIELDS].copy()
    frame["operation"] = _strings(frame["operation"]).str.upper()
    frame["news_id"] = _strings(frame["news_id"])
    frame["news_ts"] = _local_timestamps(frame["news_ts"])
    frame["news_original_ts"] = _local_timestamps(frame["news_original_ts"])
    frame["news_title"] = _strings(frame["news_title"])
    frame["news_title_cn"] = _strings(frame["news_title_cn"])
    frame["news_summary"] = _strings(frame["news_summary"])
    frame["news_source"] = _strings(frame["news_source"])
    frame["news_url"] = _strings(frame["news_url"])

    reason = pd.Series("", index=frame.index, dtype="string")

    def assign(mask: pd.Series, value: str) -> None:
        reason.loc[reason.eq("") & mask.fillna(True)] = value

    assign(
        ~frame["operation"].isin(["A", "U", "D"]),
        "invalid_operation",
    )
    assign(frame["news_id"].isna(), "missing_news_id")
    assign(frame["news_ts"].isna(), "invalid_news_ts")
    assign(
        frame["news_original_ts"].isna(),
        "missing_news_original_ts",
    )
    assign(
        frame["news_ts"] < frame["news_original_ts"],
        "news_ts_before_original_ts",
    )
    duplicated = frame.duplicated(
        ["news_id", "news_ts"],
        keep=False,
    )
    if ambiguous_news_versions is not None and len(ambiguous_news_versions):
        keys = pd.MultiIndex.from_arrays(
            [frame["news_id"], frame["news_ts"]],
            names=["news_id", "news_ts"],
        )
        duplicated = duplicated | pd.Series(
            keys.isin(ambiguous_news_versions),
            index=frame.index,
        )
    assign(duplicated, "ambiguous_same_news_id_ts")

    canonical_title = frame["news_title_cn"].combine_first(frame["news_title"])
    active = frame["operation"].ne("D")
    assign(
        active & canonical_title.isna() & frame["news_summary"].isna(),
        "empty_active_text",
    )
    valid = reason.eq("")
    quarantine = frame.loc[~valid]
    quarantine_counts = reason.loc[~valid].value_counts().sort_index().astype(int).to_dict()
    quarantine_fingerprint = _stable_frame_fingerprint(
        quarantine.assign(quarantine_reason=reason.loc[~valid]),
        [
            "news_id",
            "news_ts",
            "news_original_ts",
            "source_file_sha256",
            "source_row_number",
            "quarantine_reason",
        ],
    )
    frame = frame.loc[valid].copy()
    canonical_title = canonical_title.loc[valid].fillna("")
    summary = frame["news_summary"].fillna("")
    is_active = frame["operation"].ne("D")
    canonical_title = canonical_title.where(is_active, "")
    summary = summary.where(is_active, "")
    search_text = canonical_title.str.cat(summary, sep="\n\n").str.strip()
    title_norm = canonical_title.str.normalize("NFKC").str.lower().str.replace(r"\s+", " ", regex=True).str.strip()
    search_text_norm = search_text.str.normalize("NFKC").str.lower().str.replace(r"\s+", " ", regex=True).str.strip()
    frame["document_id"] = "ricequant:smartag:news:" + frame["news_id"].astype(str)
    frame["title"] = canonical_title.astype("string")
    frame["summary"] = summary.astype("string")
    frame["search_text"] = search_text.astype("string")
    frame["title_norm"] = title_norm.astype("string")
    frame["search_text_norm"] = search_text_norm.astype("string")
    frame["source"] = frame["news_source"].fillna("").astype("string")
    frame["url"] = frame["news_url"].fillna("").astype("string")
    frame["whitelist_flag"] = (
        pd.to_numeric(
            frame["whitelist_flag"],
            errors="coerce",
        )
        .fillna(0)
        .clip(0, 1)
        .astype("Int8")
    )
    frame["has_summary"] = summary.ne("")
    frame["is_active"] = is_active.astype(bool)

    if event_evidence is not None and not event_evidence.empty:
        if event_evidence.index.names == ["news_id", "news_ts"]:
            frame = frame.join(
                event_evidence,
                on=["news_id", "news_ts"],
                how="left",
                validate="many_to_one",
            )
        else:
            frame = frame.merge(
                event_evidence,
                on=["news_id", "news_ts"],
                how="left",
                validate="many_to_one",
            )
    else:
        frame["event_codes"] = None
        frame["event_names"] = None
        frame["max_event_importance"] = pd.Series(
            pd.NA,
            index=frame.index,
            dtype="Int8",
        )
        frame["distinct_event_count"] = pd.Series(
            0,
            index=frame.index,
            dtype="Int16",
        )
    frame["max_event_importance"] = pd.to_numeric(
        frame["max_event_importance"],
        errors="coerce",
    ).astype("Int8")
    frame["distinct_event_count"] = (
        pd.to_numeric(
            frame["distinct_event_count"],
            errors="coerce",
        )
        .fillna(0)
        .astype("Int16")
    )
    frame["event_codes"] = _joined_string_lists(frame["event_codes"])
    frame["event_names"] = _joined_string_lists(frame["event_names"])
    frame["content_fingerprint64"] = pd.util.hash_pandas_object(
        frame.loc[:, ["title", "summary", "source", "url"]],
        index=False,
        categorize=False,
    ).astype("uint64")
    frame["source_event_id"] = (
        frame["document_id"] + "|" + frame["news_ts"].astype("string") + "|" + frame["operation"].astype("string")
    ).astype("string")

    output_columns = [
        "operation",
        "is_active",
        "title",
        "summary",
        "search_text",
        "title_norm",
        "search_text_norm",
        "source",
        "url",
        "whitelist_flag",
        "max_event_importance",
        "distinct_event_count",
        "event_codes",
        "event_names",
        "has_summary",
        "content_fingerprint64",
        "source_event_id",
    ]
    output = frame.set_index(["news_ts", "news_original_ts", "document_id"]).loc[:, output_columns]
    output.index = output.index.set_names(INDEX_NAMES)
    output = output.sort_index(kind="stable")
    if not output.index.is_unique:
        raise MatrixBuildError("Smartag 规范 batch index 非唯一，quarantine gate 失效")
    return NewsNormalizationResult(
        records=output,
        quarantine_counts=quarantine_counts,
        quarantine_fingerprint_bytes=quarantine_fingerprint,
    )


def _raw_years(ctx: Any, dependency: MatrixDependency) -> tuple[str, ...]:
    relative = dependency.ref.removeprefix(".data/raw/").strip("/")
    root = ctx.project_root / ".data" / "raw" / relative
    years = tuple(path.stem for path in sorted(root.glob("*.parquet")) if path.stem.isdigit())
    if not years:
        raise MatrixBuildError(f"Smartag raw 年度分区为空: {root}")
    return years


def _load_year_event_evidence(
    ctx: Any,
    dependency: MatrixDependency,
    event_dictionary: pd.DataFrame,
    year: str,
) -> EventEvidenceResult:
    batches = [
        batch.frame
        for batch in ctx.iter_raw_batches(
            dependency,
            loader={"select_columns": list(EVENT_LABEL_FIELDS)},
            file_stems=[year],
            batch_size=STREAM_BATCH_SIZE,
        )
    ]
    labels = (
        pd.concat(batches, ignore_index=True)
        if len(batches) > 1
        else (batches[0] if batches else pd.DataFrame(columns=EVENT_LABEL_FIELDS))
    )
    return build_event_evidence(labels, event_dictionary)


def _load_year_ambiguous_news_versions(
    ctx: Any,
    dependency: MatrixDependency,
    year: str,
    *,
    ignored_source_hashes: frozenset[str] = frozenset(),
) -> AmbiguousNewsVersions:
    """只读主键列预审计，保证跨 row-group 的同刻冲突也能整体 quarantine。"""
    batches = [
        batch.frame
        for batch in ctx.iter_raw_batches(
            dependency,
            loader={
                "select_columns": [
                    "news_id",
                    "news_ts",
                    "source_file_sha256",
                ]
            },
            file_stems=[year],
            batch_size=STREAM_BATCH_SIZE,
        )
    ]
    if not batches:
        return AmbiguousNewsVersions(
            keys=pd.MultiIndex.from_arrays(
                [pd.Index([], dtype="string"), pd.DatetimeIndex([])],
                names=["news_id", "news_ts"],
            ),
            row_count=0,
        )
    keys = pd.concat(batches, ignore_index=True)
    keys["news_id"] = _strings(keys["news_id"])
    keys["news_ts"] = _local_timestamps(keys["news_ts"])
    if ignored_source_hashes:
        source_hashes = _strings(keys["source_file_sha256"])
        keys = keys.loc[~source_hashes.isin(ignored_source_hashes)]
    keys = keys.loc[keys["news_id"].notna() & keys["news_ts"].notna()]
    duplicated = keys.duplicated(["news_id", "news_ts"], keep=False)
    ambiguous = keys.loc[duplicated, ["news_id", "news_ts"]]
    return AmbiguousNewsVersions(
        keys=pd.MultiIndex.from_frame(
            ambiguous.drop_duplicates(),
            names=["news_id", "news_ts"],
        ),
        row_count=int(duplicated.sum()),
    )


def _update_delivery_signature_states(
    states: dict[str, _DeliverySignatureState],
    frame: pd.DataFrame,
    *,
    identity_fields: tuple[str, ...],
) -> None:
    required = {
        *identity_fields,
        "source_path_rel",
        "source_file_sha256",
        "source_row_number",
    }
    missing = required - set(frame.columns)
    if missing:
        raise MatrixBuildError(
            f"Smartag duplicate delivery audit 缺字段: {sorted(missing)}"
        )
    if frame.empty:
        return
    work = frame.loc[:, list(required)].copy()
    work["source_file_sha256"] = _strings(work["source_file_sha256"])
    work["source_path_rel"] = _strings(work["source_path_rel"])
    work["source_row_number"] = pd.to_numeric(
        work["source_row_number"],
        errors="coerce",
    )
    invalid = (
        work["source_file_sha256"].isna()
        | work["source_path_rel"].isna()
        | work["source_row_number"].isna()
    )
    if bool(invalid.any()):
        raise MatrixBuildError(
            "Smartag duplicate delivery audit 的 source lineage 不完整"
        )
    work["source_row_number"] = work["source_row_number"].astype("int64")
    for source_hash, group in work.groupby(
        "source_file_sha256",
        sort=True,
        dropna=False,
    ):
        ordered = group.sort_values("source_row_number", kind="stable")
        paths = ordered["source_path_rel"].drop_duplicates().tolist()
        if len(paths) != 1:
            raise MatrixBuildError(
                "同一 Smartag source_file_sha256 对应多个 source_path_rel: "
                f"{source_hash} -> {paths[:5]}"
            )
        row_numbers = ordered["source_row_number"]
        if bool(row_numbers.duplicated().any()):
            raise MatrixBuildError(
                "Smartag raw 幂等键重复: "
                f"source_file_sha256={source_hash}"
            )
        first_row = int(row_numbers.iloc[0])
        state = states.get(str(source_hash))
        if state is None:
            state = _DeliverySignatureState(
                source_file_sha256=str(source_hash),
                source_path_rel=str(paths[0]),
            )
            states[str(source_hash)] = state
        elif state.source_path_rel != str(paths[0]):
            raise MatrixBuildError(
                "Smartag source path 在流式扫描中漂移: "
                f"{source_hash}"
            )
        if first_row <= state.last_source_row_number:
            raise MatrixBuildError(
                "Smartag source_row_number 未按严格递增顺序扫描: "
                f"{source_hash}; first={first_row}; "
                f"previous={state.last_source_row_number}"
            )
        state.digest.update(
            _stable_frame_fingerprint(
                ordered,
                [*identity_fields, "source_row_number"],
            )
        )
        state.row_count += len(ordered)
        state.last_source_row_number = int(row_numbers.iloc[-1])


def _classify_duplicate_delivery_states(
    states: dict[str, _DeliverySignatureState],
    *,
    year: str,
) -> DuplicateDeliveryAudit:
    by_identity: dict[tuple[int, str], list[_DeliverySignatureState]] = {}
    for state in states.values():
        key = (state.row_count, state.digest.hexdigest())
        by_identity.setdefault(key, []).append(state)
    duplicate_hashes: set[str] = set()
    duplicate_rows = 0
    groups: list[dict[str, Any]] = []
    for (row_count, semantic_digest), candidates in sorted(
        by_identity.items()
    ):
        if len(candidates) < 2:
            continue
        ordered = sorted(
            candidates,
            key=lambda item: (
                item.source_path_rel,
                item.source_file_sha256,
            ),
        )
        canonical, *duplicates = ordered
        duplicate_hashes.update(
            item.source_file_sha256 for item in duplicates
        )
        duplicate_rows += row_count * len(duplicates)
        groups.append(
            {
                "year": year,
                "semantic_digest": semantic_digest,
                "row_count_per_source": row_count,
                "canonical_source": {
                    "source_path_rel": canonical.source_path_rel,
                    "source_file_sha256": canonical.source_file_sha256,
                },
                "duplicate_sources": [
                    {
                        "source_path_rel": item.source_path_rel,
                        "source_file_sha256": item.source_file_sha256,
                    }
                    for item in duplicates
                ],
            }
        )
    return DuplicateDeliveryAudit(
        duplicate_source_hashes=frozenset(duplicate_hashes),
        duplicate_rows=duplicate_rows,
        groups=tuple(groups),
    )


def _duplicate_delivery_sources_from_frames(
    frames: tuple[pd.DataFrame, ...],
    *,
    identity_fields: tuple[str, ...],
    year: str,
) -> DuplicateDeliveryAudit:
    states: dict[str, _DeliverySignatureState] = {}
    for frame in frames:
        _update_delivery_signature_states(
            states,
            frame,
            identity_fields=identity_fields,
        )
    return _classify_duplicate_delivery_states(states, year=year)


def _load_year_duplicate_delivery_sources(
    ctx: Any,
    dependency: MatrixDependency,
    year: str,
) -> DuplicateDeliveryAudit:
    states: dict[str, _DeliverySignatureState] = {}
    columns = [
        *NEWS_DELIVERY_IDENTITY_FIELDS,
        "source_path_rel",
        "source_file_sha256",
        "source_row_number",
    ]
    for batch in ctx.iter_raw_batches(
        dependency,
        loader={"select_columns": columns},
        file_stems=[year],
        batch_size=STREAM_BATCH_SIZE,
    ):
        _update_delivery_signature_states(
            states,
            batch.frame,
            identity_fields=NEWS_DELIVERY_IDENTITY_FIELDS,
        )
    return _classify_duplicate_delivery_states(states, year=year)


def _iter_search_corpus_frames(
    ctx: Any,
    audit: CorpusAudit,
    dependencies: tuple[MatrixDependency, ...],
):
    news_dependency, label_dependency, dictionary_dependency = dependencies
    event_dictionary = ctx.load_raw(
        dictionary_dependency,
        loader={"select_columns": list(EVENT_DICTIONARY_FIELDS)},
    )
    for year in _raw_years(ctx, news_dependency):
        duplicate_deliveries = _load_year_duplicate_delivery_sources(
            ctx,
            news_dependency,
            year,
        )
        audit.register_duplicate_deliveries(duplicate_deliveries)
        ambiguous_versions = _load_year_ambiguous_news_versions(
            ctx,
            news_dependency,
            year,
            ignored_source_hashes=(
                duplicate_deliveries.duplicate_source_hashes
            ),
        )
        audit.counters["ambiguous_news_version_keys"] += len(ambiguous_versions.keys)
        audit.counters["ambiguous_news_version_rows"] += ambiguous_versions.row_count
        evidence_result = _load_year_event_evidence(
            ctx,
            label_dependency,
            event_dictionary,
            year,
        )
        audit.update_event_evidence(evidence_result)
        for batch in ctx.iter_raw_batches(
            news_dependency,
            loader={"select_columns": list(NEWS_FIELDS)},
            file_stems=[year],
            batch_size=STREAM_BATCH_SIZE,
        ):
            raw = batch.frame
            canonical_raw = raw
            if duplicate_deliveries.duplicate_source_hashes:
                source_hashes = _strings(raw["source_file_sha256"])
                canonical_raw = raw.loc[
                    ~source_hashes.isin(
                        duplicate_deliveries.duplicate_source_hashes
                    )
                ]
            result = normalize_smartag_news_events(
                canonical_raw,
                event_evidence=evidence_result.evidence,
                ambiguous_news_versions=ambiguous_versions.keys,
            )
            audit.update(raw, result)
            if not result.records.empty:
                yield result.records


class SmartagMarketNewsPitSearchMatrix(BaseMatrix):
    """Smartag 标题+摘要的无 Topic、工具侧 PIT 检索语料。"""

    matrix_name = "ricequant_cn_market_news_pit_search"
    source = "ricequant"
    author = "panyue"
    version = "v1.3.4"
    matrix_source = "ricequant.cn_news_smartag.news_info + news_event_label + event_dictionary"
    transform_desc = (
        "按年度和row-group流式规范Smartag A/U/D事件；ann_date=news_ts，"
        "biz_date=news_original_ts；无Topic、无LLM标注，供应商事件重要度"
        "仅作为无关键词检索的可解释排序证据"
    )
    derivation = "Smartag source-normalized PIT market-news search corpus"
    owner_code = "RICEQUANT_SMARTAG_MARKET_NEWS_SEARCH_V1"
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build ricequant_cn_market_news_pit_search --force"
    scope = "Smartag 新闻、政府网站及其覆盖的政策类标题与摘要"
    adjusted = "not applicable"
    frequency = "event_search_corpus"
    known_limitations = (
        "当前只有规范标题与摘要，没有新闻正文。",
        "不做Topic分类；不作为ContextNetwork固定输入或训练标签。",
        "news_ts早于news_original_ts、业务时点缺失及同刻冲突记录被quarantine。",
        "业务字段序列完全相同的整包重复交付先确定性折叠并保留manifest血缘。",
        "供应商事件重要度仅在事件字典inclusion_date不晚于新闻可见时点时可用。",
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_news_smartag/news_info",
            ref_type="raw",
            fields=NEWS_FIELDS,
        ),
        MatrixDependency(
            ref=".data/raw/ricequant/cn_news_smartag/news_event_label",
            ref_type="raw",
            fields=EVENT_LABEL_FIELDS,
        ),
        MatrixDependency(
            ref=".data/raw/ricequant/cn_news_smartag/event_dictionary",
            ref_type="raw",
            fields=EVENT_DICTIONARY_FIELDS,
        ),
    )

    def build(self, ctx: Any) -> MatrixFrameStream:
        audit = CorpusAudit()
        dependencies = tuple(self.definition().dependencies)
        return MatrixFrameStream(
            frames=_iter_search_corpus_frames(
                ctx,
                audit,
                dependencies,
            ),
            manifest_factory=audit.manifest,
        )
