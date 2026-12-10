"""RiceQuant API 新闻的无 Topic、工具侧 PIT 检索语料。"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any

import pandas as pd

from data.matrix.ricequant.cn_news_smartag import (
    EVENT_LIST_ENCODING,
    INDEX_NAMES,
    SEARCH_CONTRACT_VERSION,
    _joined_string_lists,
    _local_timestamps,
    _stable_frame_fingerprint,
    _strings,
)
from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixFrameStream
from quant_core.matrix.raw_loader import MatrixBuildError

SEARCH_CORPUS_MATRIX = "ricequant_cn_stock_news_pit_search"
STREAM_BATCH_SIZE = 100_000

RAW_FIELDS = (
    "secu_code",
    "datetime",
    "news_id",
    "title",
    "original_time",
    "url",
    "source",
    "pit_valid",
    "capture_ts",
    "source_api",
    "query_start",
    "query_end",
)


@dataclass(frozen=True)
class StockNewsNormalizationResult:
    records: pd.DataFrame
    quarantine_counts: dict[str, int]
    quarantine_fingerprint_bytes: bytes
    collapsed_association_rows: int


@dataclass
class StockNewsCorpusAudit:
    """流式累加 API 新闻 corpus 审计，不保留 quarantine 正文。"""

    counters: Counter[str] = field(default_factory=Counter)
    quarantine_counts: Counter[str] = field(default_factory=Counter)
    source_file_hashes: set[str] = field(default_factory=set)
    source_months: set[str] = field(default_factory=set)
    source_apis: set[str] = field(default_factory=set)
    _record_digest: Any = field(default_factory=sha256)
    _quarantine_digest: Any = field(default_factory=sha256)

    def register_partition(self, path: Path) -> None:
        digest = sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        self.source_file_hashes.add(digest.hexdigest())
        self.source_months.add(path.stem)

    def update(
        self,
        raw: pd.DataFrame,
        result: StockNewsNormalizationResult,
    ) -> None:
        self.counters["raw_rows"] += len(raw)
        self.counters["output_rows"] += len(result.records)
        self.counters["collapsed_association_rows"] += (
            result.collapsed_association_rows
        )
        self.quarantine_counts.update(result.quarantine_counts)
        self.source_apis.update(
            _strings(raw["source_api"]).dropna().astype(str).unique().tolist()
        )
        if not result.records.empty:
            payload = result.records.reset_index()
            self._record_digest.update(
                _stable_frame_fingerprint(
                    payload,
                    [*INDEX_NAMES, "operation", "content_fingerprint64"],
                )
            )
        self._quarantine_digest.update(result.quarantine_fingerprint_bytes)

    def manifest(self) -> dict[str, Any]:
        identity = {
            "contract_version": SEARCH_CONTRACT_VERSION,
            "source_adapter": "ricequant_stock_news",
            "source_file_hashes": sorted(self.source_file_hashes),
            "source_months": sorted(self.source_months),
            "record_digest": self._record_digest.hexdigest(),
            "quarantine_digest": self._quarantine_digest.hexdigest(),
            "quarantine_counts": dict(sorted(self.quarantine_counts.items())),
        }
        corpus_version = sha256(
            json.dumps(
                identity,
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
            "source_adapter": "ricequant_stock_news",
            "topic_tagging": False,
            "llm_labeling": False,
            "active_training_channel": False,
            "event_list_encoding": EVENT_LIST_ENCODING,
            "source_months": sorted(self.source_months),
            "source_file_hashes": sorted(self.source_file_hashes),
            "source_apis": sorted(self.source_apis),
            "counters": dict(sorted(self.counters.items())),
            "operation_counts": {"A": int(self.counters["output_rows"])},
            "has_revisions_or_tombstones": False,
            "ranking_fields": ["related_security_count"],
            "quarantine_counts": dict(sorted(self.quarantine_counts.items())),
            "record_digest": self._record_digest.hexdigest(),
            "quarantine_digest": self._quarantine_digest.hexdigest(),
        }


def normalize_ricequant_stock_news(
    raw: pd.DataFrame,
) -> StockNewsNormalizationResult:
    """把一个有界月分区投影为与 Smartag 相同的检索记录 schema。"""

    missing = set(RAW_FIELDS) - set(raw.columns)
    if missing:
        raise MatrixBuildError(f"RiceQuant stock news 缺字段: {sorted(missing)}")
    frame = raw.loc[:, RAW_FIELDS].copy()
    frame["secu_code"] = _strings(frame["secu_code"])
    frame["news_id"] = _strings(frame["news_id"])
    frame["datetime"] = _local_timestamps(frame["datetime"])
    frame["original_time"] = _local_timestamps(frame["original_time"])
    frame["title"] = _strings(frame["title"])
    frame["source"] = _strings(frame["source"])
    frame["url"] = _strings(frame["url"])

    reason = pd.Series("", index=frame.index, dtype="string")

    def assign(mask: pd.Series, value: str) -> None:
        reason.loc[reason.eq("") & mask.fillna(True)] = value

    assign(frame["secu_code"].isna(), "missing_secu_code")
    assign(frame["news_id"].isna(), "missing_news_id")
    assign(frame["datetime"].isna(), "invalid_datetime")
    assign(frame["original_time"].isna(), "missing_original_time")
    assign(
        frame["datetime"] < frame["original_time"],
        "datetime_before_original_time",
    )
    assign(~frame["pit_valid"].fillna(False).astype(bool), "pit_invalid")
    assign(frame["title"].isna(), "empty_title")
    duplicated = frame.duplicated(
        ["secu_code", "datetime", "news_id"],
        keep=False,
    )
    assign(duplicated, "ambiguous_same_event_key")

    candidate = frame.loc[reason.eq("")]
    association_key = ["news_id", "datetime"]
    duplicated_news = candidate.duplicated(association_key, keep=False)
    if bool(duplicated_news.any()):
        conflict_columns = ["title", "original_time", "url", "source"]
        conflicts = (
            candidate.loc[duplicated_news]
            .groupby(association_key, sort=False, dropna=False)[
                conflict_columns
            ]
            .nunique(dropna=False)
            .gt(1)
            .any(axis=1)
        )
        conflict_keys = conflicts.index[conflicts]
        if len(conflict_keys):
            keys = pd.MultiIndex.from_frame(frame.loc[:, association_key])
            assign(
                pd.Series(keys.isin(conflict_keys), index=frame.index),
                "ambiguous_news_associations",
            )

    valid = reason.eq("")
    quarantine = frame.loc[~valid].assign(
        quarantine_reason=reason.loc[~valid]
    )
    quarantine_counts = (
        reason.loc[~valid].value_counts().sort_index().astype(int).to_dict()
    )
    quarantine_fingerprint = _stable_frame_fingerprint(
        quarantine,
        [
            "secu_code",
            "news_id",
            "datetime",
            "original_time",
            "quarantine_reason",
        ],
    )

    frame = frame.loc[valid].copy().sort_values(
        ["news_id", "datetime", "secu_code"],
        kind="stable",
    )
    import pyarrow as pa

    association_table = pa.Table.from_pandas(
        frame.loc[:, ["news_id", "datetime", "secu_code"]],
        preserve_index=False,
    )
    associations = (
        association_table.group_by(["news_id", "datetime"])
        .aggregate(
            [
                ("secu_code", "list"),
                ("secu_code", "count_distinct"),
            ]
        )
        .to_pandas()
        .rename(
            columns={
                "secu_code_list": "related_secu_codes",
                "secu_code_count_distinct": "related_security_count",
            }
        )
    )
    associations["related_secu_codes"] = _joined_string_lists(
        associations["related_secu_codes"]
    )
    associations["related_security_count"] = pd.to_numeric(
        associations["related_security_count"],
        errors="raise",
    ).astype("Int16")
    raw_valid_association_rows = len(frame)
    frame = frame.drop_duplicates(["news_id", "datetime"], keep="first")
    frame = frame.merge(
        associations,
        on=["news_id", "datetime"],
        how="left",
        validate="one_to_one",
    )
    collapsed_association_rows = raw_valid_association_rows - len(frame)
    title = frame["title"].fillna("")
    title_norm = (
        title.str.normalize("NFKC")
        .str.lower()
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
    )
    frame["operation"] = pd.Series("A", index=frame.index, dtype="string")
    frame["is_active"] = True
    frame["document_id"] = (
        "ricequant:api-news:" + frame["news_id"].astype(str)
    ).astype("string")
    frame["summary"] = pd.Series("", index=frame.index, dtype="string")
    frame["search_text"] = title.astype("string")
    frame["title_norm"] = title_norm.astype("string")
    frame["search_text_norm"] = title_norm.astype("string")
    frame["source"] = frame["source"].fillna("").astype("string")
    frame["url"] = frame["url"].fillna("").astype("string")
    frame["whitelist_flag"] = pd.Series(0, index=frame.index, dtype="Int8")
    frame["max_event_importance"] = pd.Series(pd.NA, index=frame.index, dtype="Int8")
    frame["distinct_event_count"] = pd.Series(0, index=frame.index, dtype="Int16")
    frame["event_codes"] = pd.Series("", index=frame.index, dtype="string")
    frame["event_names"] = pd.Series("", index=frame.index, dtype="string")
    frame["has_summary"] = False
    frame["content_fingerprint64"] = pd.util.hash_pandas_object(
        frame.loc[:, ["title", "source", "url"]],
        index=False,
        categorize=False,
    ).astype("uint64")
    frame["source_event_id"] = (
        frame["document_id"]
        + "|"
        + frame["datetime"].astype("string")
        + "|A"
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
        "related_secu_codes",
        "related_security_count",
        "has_summary",
        "content_fingerprint64",
        "source_event_id",
    ]
    output = frame.set_index(
        ["datetime", "original_time", "document_id"]
    ).loc[:, output_columns]
    output.index = output.index.set_names(INDEX_NAMES)
    output = output.sort_index(kind="stable")
    if not output.index.is_unique:
        raise MatrixBuildError(
            "RiceQuant API 新闻规范 batch index 非唯一，quarantine gate 失效"
        )
    return StockNewsNormalizationResult(
        records=output,
        quarantine_counts=quarantine_counts,
        quarantine_fingerprint_bytes=quarantine_fingerprint,
        collapsed_association_rows=collapsed_association_rows,
    )


def _raw_month_paths(
    ctx: Any,
    dependency: MatrixDependency,
) -> tuple[Path, ...]:
    relative = dependency.ref.removeprefix(".data/raw/").strip("/")
    root = ctx.project_root / ".data" / "raw" / relative
    paths = tuple(
        path
        for path in sorted(root.glob("*.parquet"))
        if len(path.stem) == 7
        and path.stem[4] == "-"
        and path.stem[:4].isdigit()
        and path.stem[5:].isdigit()
    )
    if not paths:
        raise MatrixBuildError(f"RiceQuant API 新闻月分区为空: {root}")
    return paths


def _iter_search_corpus_frames(
    ctx: Any,
    audit: StockNewsCorpusAudit,
    dependency: MatrixDependency,
):
    for path in _raw_month_paths(ctx, dependency):
        audit.register_partition(path)
        batches = [
            batch.frame
            for batch in ctx.iter_raw_batches(
                dependency,
                loader={"select_columns": list(RAW_FIELDS)},
                file_stems=[path.stem],
                batch_size=STREAM_BATCH_SIZE,
            )
        ]
        raw = (
            pd.concat(batches, ignore_index=True)
            if len(batches) > 1
            else (batches[0] if batches else pd.DataFrame(columns=RAW_FIELDS))
        )
        result = normalize_ricequant_stock_news(raw)
        audit.update(raw, result)
        if not result.records.empty:
            yield result.records


class RiceQuantStockNewsPitSearchMatrix(BaseMatrix):
    """RiceQuant API 标题新闻的无 Topic、工具侧 PIT 检索语料。"""

    matrix_name = "ricequant_cn_stock_news_pit_search"
    source = "ricequant"
    author = "panyue"
    version = "v1.3.3"
    matrix_source = "ricequant.cn_cs_news_sentiment via news.get_stock_news"
    transform_desc = (
        "按自然月规范RiceQuant API新闻；ann_date=datetime，"
        "biz_date=original_time；无Topic、无摘要、无LLM标注，"
        "供应商情绪与公司相关度不进入检索排序"
    )
    derivation = "RiceQuant API source-normalized PIT market-news search corpus"
    owner_code = "RICEQUANT_STOCK_NEWS_SEARCH_V1"
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build ricequant_cn_stock_news_pit_search --force"
    scope = "RiceQuant A股关联新闻标题"
    adjusted = "not applicable"
    frequency = "event_search_corpus"
    known_limitations = (
        "API只提供标题，没有摘要或正文。",
        "同一新闻关联多只股票时按news_id聚合，并保留关联股票集合与数量。",
        "不做Topic分类；供应商情绪、相关度与三分类权重不进入检索语料。",
        "datetime早于original_time或pit_valid=False的记录被quarantine。",
        "当前本地5个账号的新闻授权截至2024-12-31，2025年以后尚未覆盖。",
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_news_sentiment",
            ref_type="raw",
            fields=RAW_FIELDS,
        ),
    )

    def build(self, ctx: Any) -> MatrixFrameStream:
        audit = StockNewsCorpusAudit()
        dependency = tuple(self.definition().dependencies)[0]
        return MatrixFrameStream(
            frames=_iter_search_corpus_frames(ctx, audit, dependency),
            manifest_factory=audit.manifest,
        )
